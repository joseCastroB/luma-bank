"""
HU17: notificación de operaciones monetarias.

Cada operación completada deja un aviso (`notificacion`) por cliente
involucrado, dentro de la misma transacción de base de datos que mueve el
dinero. El correo se envía apenas esa transacción se confirma: si la operación
se revierte no sale ningún correo, y un fallo del correo nunca deshace la
operación. `fecha_envio_correo` registra cuándo salió cada aviso.
"""

from __future__ import annotations

import logging
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Notification

from .models import Account, Transaction

logger = logging.getLogger("luma.notifications")

_SYMBOL = {"PEN": "S/", "USD": "US$"}

_KIND = {
    Transaction.Kind.OWN_TRANSFER: Notification.Kind.TRANSFER,
    Transaction.Kind.THIRD_PARTY_TRANSFER: Notification.Kind.TRANSFER,
    Transaction.Kind.INTERBANK_TRANSFER: Notification.Kind.TRANSFER,
    Transaction.Kind.CARD_PURCHASE: Notification.Kind.CARD,
    Transaction.Kind.LOAN_DISBURSEMENT: Notification.Kind.LOAN,
    Transaction.Kind.LOAN_PAYMENT: Notification.Kind.LOAN,
}


def money(amount, currency: str) -> str:
    return f"{_SYMBOL.get(currency, currency)} {amount:,.2f}"


def _mask(number: str | None) -> str:
    return f"****{number[-4:]}" if number else "-"


def _title(tx: Transaction, *, debit: bool, credit: bool) -> str:
    """Resumen en una línea, desde el punto de vista del cliente que lo recibe."""
    amount = money(tx.amount, tx.currency)
    credited = money(tx.destination_amount or tx.amount, tx.destination_currency or tx.currency)
    kind = tx.kind
    if kind == Transaction.Kind.CURRENCY_EXCHANGE:
        return f"Convertiste {amount} a {credited}"
    if kind == Transaction.Kind.OWN_TRANSFER:
        return f"Transferiste {amount} entre tus cuentas"
    if kind == Transaction.Kind.THIRD_PARTY_TRANSFER:
        if debit:
            return f"Transferiste {amount} a la cuenta {_mask(tx.destination_account.number)}"
        return f"Recibiste {amount} de la cuenta {_mask(tx.source_account.number)}"
    if kind == Transaction.Kind.INTERBANK_TRANSFER:
        bank = tx.external_destination_bank or "otro banco"
        return f"Transferiste {amount} a {bank} {_mask(tx.external_destination_number)}"
    if kind == Transaction.Kind.CARD_PURCHASE:
        return f"Compra de {amount} con tu tarjeta"
    if kind == Transaction.Kind.DEPOSIT:
        return f"Recibiste un depósito de {amount}"
    if kind == Transaction.Kind.INTEREST:
        return f"Abonamos {amount} de intereses a tu cuenta"
    label = tx.get_kind_display()
    return f"{label[:1].upper()}{label[1:]} de {amount}"


def _lines(tx: Transaction, accounts: list[tuple[str, Account]]) -> list[str]:
    lines = []
    for direction, account in accounts:
        if direction == "debit":
            charged = tx.amount + tx.fee
            balance = tx.source_balance_after
            lines.append(
                f"Cargo de {money(charged, tx.currency)} en tu cuenta {_mask(account.number)}. "
                f"Saldo: {money(balance, account.currency)}."
            )
        else:
            credited = tx.destination_amount or tx.amount
            currency = tx.destination_currency or tx.currency
            balance = tx.destination_balance_after
            lines.append(
                f"Abono de {money(credited, currency)} en tu cuenta {_mask(account.number)}. "
                f"Saldo: {money(balance, account.currency)}."
            )
    if tx.fee:
        lines.append(f"Comisión: {money(tx.fee, tx.currency)}.")
    if tx.exchange_rate:
        lines.append(f"Tipo de cambio aplicado: {tx.exchange_rate}.")
    if tx.concept:
        lines.append(f"Detalle: {tx.concept}.")
    return lines


def record_operation(tx: Transaction) -> list[Notification]:
    """
    Crea el aviso de cada cliente involucrado y programa su correo. Se llama
    dentro de la transacción que completa la operación.
    """
    by_user: dict[int, list[tuple[str, Account]]] = {}
    if tx.source_account is not None:
        by_user.setdefault(tx.source_account.user_id, []).append(("debit", tx.source_account))
    if tx.destination_account is not None:
        by_user.setdefault(tx.destination_account.user_id, []).append(
            ("credit", tx.destination_account)
        )

    notifications = []
    for user_id, accounts in by_user.items():
        directions = {direction for direction, _ in accounts}
        notifications.append(
            Notification.objects.create(
                user_id=user_id,
                transaction=tx,
                kind=_KIND.get(tx.kind, Notification.Kind.OPERATION),
                title=_title(tx, debit="debit" in directions, credit="credit" in directions)[:120],
                body=" ".join(_lines(tx, accounts))[:500],
            )
        )

    ids = [n.pk for n in notifications]
    # robust=True: si el correo falla tras confirmar, la operación ya hecha no responde 500.
    transaction.on_commit(lambda: send_emails(ids), robust=True)
    return notifications


def _email_text(notification: Notification) -> str:
    user = notification.user
    tx = notification.transaction
    when = timezone.localtime(tx.completed_at or tx.created_at)
    return (
        f"Hola, {user.first_name or user.email}.\n\n"
        f"{notification.title}.\n\n"
        f"{notification.body}\n\n"
        f"Código de operación: {tx.operation_code}\n"
        f"Fecha: {when:%d/%m/%Y a las %H:%M}\n\n"
        "Si no reconoces esta operación, congela tu tarjeta desde la banca web y "
        "contacta a soporte de Luma Bank."
    )


def send_emails(notification_ids: list[int]) -> int:
    """Envía los correos pendientes y marca la hora de envío. Devuelve cuántos salieron."""
    if not settings.OPERATION_EMAILS_ENABLED:
        return 0
    sent = 0
    pending = Notification.objects.filter(
        pk__in=notification_ids, emailed_at__isnull=True
    ).select_related("user", "transaction")
    for notification in pending:
        try:
            send_mail(
                f"Luma Bank: {notification.title}",
                _email_text(notification),
                settings.DEFAULT_FROM_EMAIL,
                [notification.user.email],
            )
        except (SMTPException, OSError):
            logger.exception("No se pudo enviar la notificación %s", notification.pk)
            continue
        notification.emailed_at = timezone.now()
        notification.save(update_fields=["emailed_at"])
        sent += 1
    return sent
