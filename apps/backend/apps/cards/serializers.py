"""Validación de entrada y formato de salida de la API de tarjetas."""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from apps.banking.serializers import _AmountSerializer

from . import services
from .models import Card, CardTransaction


class IssueCardSerializer(serializers.Serializer):
    account_number = serializers.CharField(max_length=20)


class FreezeSerializer(serializers.Serializer):
    frozen = serializers.BooleanField()


class OnlinePurchasesSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()


class DailyLimitSerializer(serializers.Serializer):
    daily_limit = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), coerce_to_string=False
    )


class PurchaseSerializer(_AmountSerializer):
    merchant = serializers.CharField(max_length=120, trim_whitespace=True)
    # Canal de la compra: por internet (comercio electrónico) o presencial.
    online = serializers.BooleanField(default=False)


def card_payload(card: Card) -> dict:
    currency = card.account.currency
    spent = services.spent_today(card)
    status = Card.Status.EXPIRED if services.is_expired(card) else card.status
    return {
        "id": card.pk,
        "kind": card.kind,
        "brand": card.brand,
        "last4": card.last4,
        "holder_name": card.holder_name,
        "expiry": f"{card.expiry_month:02d}/{card.expiry_year % 100:02d}",
        "status": status,
        "status_label": Card.Status(status).label,
        "frozen": card.status == Card.Status.FROZEN,
        "account_number": card.account.number,
        "currency": currency,
        "daily_limit": f"{card.daily_limit:.2f}",
        "max_daily_limit": f"{services.max_daily_limit(currency):.2f}",
        "spent_today": f"{spent:.2f}",
        "available_today": f"{max(card.daily_limit - spent, Decimal('0')):.2f}",
        "online_purchases_enabled": card.online_purchases_enabled,
        "created_at": card.created_at,
    }


def card_transaction_payload(card_tx: CardTransaction) -> dict:
    return {
        "id": card_tx.pk,
        "merchant": card_tx.merchant,
        "amount": f"{card_tx.amount:.2f}",
        "currency": card_tx.currency,
        "online": card_tx.is_online,
        "status": card_tx.status,
        "status_label": card_tx.get_status_display(),
        "approved": card_tx.status != CardTransaction.Status.DECLINED,
        "decline_reason": card_tx.decline_reason,
        "decline_message": services.DECLINE_MESSAGES.get(card_tx.decline_reason, ""),
        "authorization_code": card_tx.authorization_code,
        "operation_code": card_tx.transaction.operation_code if card_tx.transaction_id else None,
        "created_at": card_tx.created_at,
    }
