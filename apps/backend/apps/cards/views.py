"""API de la tarjeta de débito virtual (HU15)."""

from __future__ import annotations

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.services import audit
from apps.banking.views import BankingView

from . import serializers, services
from .models import Card

RECENT_PURCHASES = 20


def _audit_card(request, action: str, card: Card, **metadata) -> None:
    audit.record(request, action, entity="tarjeta", entity_id=str(card.pk), **metadata)


def _user_cards(user):
    return (
        Card.objects.filter(user=user, kind=Card.Kind.DEBIT)
        .exclude(status=Card.Status.CANCELLED)
        .select_related("account")
        .order_by("created_at")
    )


class CardsView(BankingView):
    def get(self, request):
        return Response({"cards": [serializers.card_payload(c) for c in _user_cards(request.user)]})

    def post(self, request):
        serializer = serializers.IssueCardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        card = services.issue_virtual_card(request.user, **serializer.validated_data)
        _audit_card(request, "card.issue", card, last4=card.last4)
        return Response(serializers.card_payload(card), status=status.HTTP_201_CREATED)


class CardDetailView(BankingView):
    def get(self, request, card_id):
        card = get_object_or_404(_user_cards(request.user), pk=card_id)
        return Response(serializers.card_payload(card))


class CardFreezeView(BankingView):
    def post(self, request, card_id):
        serializer = serializers.FreezeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        frozen = serializer.validated_data["frozen"]
        card = services.set_frozen(request.user, card_id, frozen=frozen)
        _audit_card(request, "card.freeze" if frozen else "card.unfreeze", card)
        return Response(serializers.card_payload(card))


class CardOnlinePurchasesView(BankingView):
    def post(self, request, card_id):
        serializer = serializers.OnlinePurchasesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enabled = serializer.validated_data["enabled"]
        card = services.set_online_purchases(request.user, card_id, enabled=enabled)
        _audit_card(
            request,
            "card.online_purchases_on" if enabled else "card.online_purchases_off",
            card,
        )
        return Response(serializers.card_payload(card))


class CardDailyLimitView(BankingView):
    def put(self, request, card_id):
        serializer = serializers.DailyLimitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        previous = get_object_or_404(_user_cards(request.user), pk=card_id).daily_limit
        card = services.set_daily_limit(
            request.user, card_id, limit=serializer.validated_data["daily_limit"]
        )
        _audit_card(
            request,
            "card.daily_limit",
            card,
            previous=str(previous),
            current=str(card.daily_limit),
        )
        return Response(serializers.card_payload(card))


class CardPurchasesView(BankingView):
    """
    Consumos de la tarjeta. El POST simula una compra en un comercio, para
    probar la tarjeta sin una red de pagos real (se apaga en producción con
    `CARD_PURCHASE_SIMULATOR_ENABLED=False`).
    """

    throttle_scope = "card_purchase"

    def get_throttles(self):
        # Solo se limita la simulación de compras; consultar el listado es libre.
        if self.request.method == "POST":
            return [ScopedRateThrottle()]
        return super().get_throttles()

    def get(self, request, card_id):
        card = get_object_or_404(_user_cards(request.user), pk=card_id)
        purchases = card.transactions.select_related("transaction").order_by("-created_at", "-pk")
        return Response(
            {
                "purchases": [
                    serializers.card_transaction_payload(p) for p in purchases[:RECENT_PURCHASES]
                ]
            }
        )

    def post(self, request, card_id):
        if not settings.CARD_PURCHASE_SIMULATOR_ENABLED:
            return Response(
                {"detail": "El simulador de compras no está disponible.", "code": "disabled"},
                status=status.HTTP_404_NOT_FOUND,
            )
        card = get_object_or_404(_user_cards(request.user), pk=card_id)
        serializer = serializers.PurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = services.authorize_purchase(card, **serializer.validated_data)
        card_tx = result.card_transaction
        _audit_card(
            request,
            "card.purchase" if result.approved else "card.purchase_declined",
            card,
            amount=str(card_tx.amount),
            currency=card_tx.currency,
            online=card_tx.is_online,
            reason=result.reason,
        )
        # Un rechazo es una respuesta válida de la red de pagos, no un error de la API.
        return Response(
            serializers.card_transaction_payload(card_tx), status=status.HTTP_201_CREATED
        )
