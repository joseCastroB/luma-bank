"""
Tarjeta de débito virtual: emisión, congelamiento, límite diario y consumos.

Por PCI DSS el número completo (PAN) nunca se guarda: se genera, se conservan
los últimos 4 dígitos y la tarjeta se identifica con un token opaco.

Un consumo bloquea primero la tarjeta y luego la cuenta: así dos compras
simultáneas no pueden rebasar juntas el límite diario.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.banking import services as banking
from apps.banking.models import Account, Transaction

from .models import Card, CardTransaction

BankingError = banking.BankingError

# BIN ficticio de Luma Bank (Visa empieza en 4).
_BIN = "455788"
VALID_YEARS = 5
# Lo que el comercio ve como motivo; el detalle queda en `decline_reason`.
DECLINE_MESSAGES = {
    "card_frozen": "Tu tarjeta está congelada. Descongélala para volver a usarla.",
    "card_inactive": "La tarjeta no está activa.",
    "card_expired": "La tarjeta está vencida.",
    "online_purchases_disabled": "Las compras por internet están desactivadas en tu tarjeta.",
    "daily_limit_exceeded": "La compra supera tu límite diario de consumo.",
    "insufficient_funds": "Saldo insuficiente en la cuenta asociada.",
    "account_inactive": "La cuenta asociada a la tarjeta no está activa.",
}


def _generate_pan() -> str:
    body = _BIN + "".join(secrets.choice("0123456789") for _ in range(9))
    return body + banking._luhn_check_digit(body)


def _generate_token() -> str:
    for _ in range(10):
        token = f"tok_{secrets.token_hex(24)}"
        if not Card.objects.filter(token=token).exists():
            return token
    raise RuntimeError("No se pudo generar un token de tarjeta único.")


def _holder_name(user) -> str:
    name = f"{user.first_name} {user.last_name}".strip() or user.email.split("@")[0]
    return name.upper()[:150]


def _own_card(user, card_id: int, *, lock: bool = False) -> Card:
    # La cuenta es nullable (LEFT JOIN): solo se bloquea la fila de la tarjeta.
    cards = Card.objects.select_related("account")
    if lock:
        cards = cards.select_for_update(of=("self",))
    card = cards.filter(user=user, pk=card_id, kind=Card.Kind.DEBIT).first()
    if card is None:
        raise BankingError("No encontramos esa tarjeta.", code="card_not_found", status=404)
    return card


def is_expired(card: Card, today=None) -> bool:
    today = today or timezone.localdate()
    return (card.expiry_year, card.expiry_month) < (today.year, today.month)


def max_daily_limit(currency: str) -> Decimal:
    return settings.CARD_MAX_DAILY_LIMIT[currency]


def _start_of_today() -> datetime:
    return timezone.make_aware(datetime.combine(timezone.localdate(), time.min))


def spent_today(card: Card) -> Decimal:
    """Consumos aprobados del día (hora de Lima): son los que cuentan para el límite."""
    total = card.transactions.filter(
        created_at__gte=_start_of_today(),
        status__in=[CardTransaction.Status.AUTHORIZED, CardTransaction.Status.SETTLED],
    ).aggregate(total=Sum("amount"))["total"]
    return total or Decimal("0")


# --- Gestión ------------------------------------------------------------


def issue_virtual_card(user, *, account_number: str) -> Card:
    """Emite una tarjeta de débito virtual asociada a una cuenta del cliente."""
    banking._require_verified(user)
    account = banking._own_account(user, account_number)
    if account.status != Account.Status.ACTIVE:
        raise BankingError("La cuenta no está activa.", code="account_inactive", status=409)

    with transaction.atomic():
        # Serializa las emisiones sobre la cuenta: una sola tarjeta vigente por cuenta.
        [account] = banking._lock(account)
        if account.cards.exclude(status=Card.Status.CANCELLED).exists():
            raise BankingError(
                "Esta cuenta ya tiene una tarjeta de débito virtual.",
                code="card_exists",
                status=409,
            )
        today = timezone.localdate()
        return Card.objects.create(
            user=user,
            account=account,
            kind=Card.Kind.DEBIT,
            brand="Visa",
            token=_generate_token(),
            last4=_generate_pan()[-4:],
            holder_name=_holder_name(user),
            expiry_month=today.month,
            expiry_year=today.year + VALID_YEARS,
            daily_limit=settings.CARD_DEFAULT_DAILY_LIMIT[account.currency],
        )


def _require_usable(card: Card) -> None:
    """Solo una tarjeta activa o congelada por el cliente admite cambios."""
    if card.status not in (Card.Status.ACTIVE, Card.Status.FROZEN) or is_expired(card):
        raise BankingError("Esta tarjeta ya no se puede usar.", code="card_inactive", status=409)


def set_frozen(user, card_id: int, *, frozen: bool) -> Card:
    """Congela o descongela la tarjeta. Una vencida o cancelada no cambia de estado."""
    with transaction.atomic():
        card = _own_card(user, card_id, lock=True)
        _require_usable(card)
        card.status = Card.Status.FROZEN if frozen else Card.Status.ACTIVE
        card.save(update_fields=["status"])
        return card


def set_daily_limit(user, card_id: int, *, limit: Decimal) -> Card:
    with transaction.atomic():
        card = _own_card(user, card_id, lock=True)
        maximum = max_daily_limit(card.account.currency)
        if limit > maximum:
            raise BankingError(
                f"El límite diario máximo es {card.account.currency} {maximum}.",
                code="limit_too_high",
            )
        card.daily_limit = limit
        card.save(update_fields=["daily_limit"])
        return card


def set_online_purchases(user, card_id: int, *, enabled: bool) -> Card:
    """HU16: activa o desactiva las compras por internet de la tarjeta."""
    with transaction.atomic():
        card = _own_card(user, card_id, lock=True)
        _require_usable(card)
        card.online_purchases_enabled = enabled
        card.save(update_fields=["online_purchases_enabled"])
        return card


# --- Consumos -------------------------------------------------------------


@dataclass
class PurchaseResult:
    card_transaction: CardTransaction
    approved: bool
    reason: str = ""

    @property
    def message(self) -> str:
        return DECLINE_MESSAGES.get(self.reason, "")


def _decline_reason(card: Card, amount: Decimal, *, online: bool) -> str:
    if card.status == Card.Status.FROZEN:
        return "card_frozen"
    if card.status != Card.Status.ACTIVE:
        return "card_inactive"
    if is_expired(card):
        return "card_expired"
    if online and not card.online_purchases_enabled:
        return "online_purchases_disabled"
    if spent_today(card) + amount > card.daily_limit:
        return "daily_limit_exceeded"
    return ""


def authorize_purchase(
    card: Card, *, merchant: str, amount: Decimal, online: bool = False
) -> PurchaseResult:
    """
    Autoriza (y liquida en el acto) un consumo con la tarjeta, como lo haría la
    red de pagos. Un rechazo también se registra, para que el cliente lo vea.
    """
    with transaction.atomic():
        card = Card.objects.select_for_update().get(pk=card.pk)
        reason = _decline_reason(card, amount, online=online)
        tx = None
        if not reason:
            try:
                # Punto de guardado: si la cuenta rechaza el cargo, no queda nada a medias.
                with transaction.atomic():
                    [account] = banking._lock(card.account)
                    tx = banking.settle(
                        kind=Transaction.Kind.CARD_PURCHASE,
                        amount=amount,
                        source=account,
                        concept=(
                            f"Compra {'por internet' if online else 'con tarjeta'} "
                            f"****{card.last4} en {merchant}"
                        ),
                    )
            except BankingError as exc:
                reason = exc.code or "declined"

        approved = not reason
        card_tx = CardTransaction.objects.create(
            card=card,
            transaction=tx,
            merchant=merchant[:120],
            amount=amount,
            currency=card.account.currency,
            is_online=online,
            status=CardTransaction.Status.SETTLED if approved else CardTransaction.Status.DECLINED,
            authorization_code=secrets.token_hex(3).upper() if approved else None,
            decline_reason=reason,
        )
        return PurchaseResult(card_transaction=card_tx, approved=approved, reason=reason)
