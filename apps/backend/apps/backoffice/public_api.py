"""API pública del sitio institucional: tasas y tarifario, y Libro de Reclamaciones."""

from __future__ import annotations

import re
from decimal import Decimal

from django.conf import settings
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.services.audit import client_ip
from apps.banking import exchange_rates
from apps.banking.serializers import savings_rates

from . import complaints
from .models import Complaint


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


class PublicRatesView(APIView):
    """TREA vigente, tipo de cambio y tarifario, sin iniciar sesión (HU01)."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request):
        try:
            rate = exchange_rates.current_rate()
            exchange = {
                "buy": str(rate.buy),
                "sell": str(rate.sell),
                "date": rate.date,
                "source": rate.source,
            }
        except exchange_rates.ExchangeRateUnavailable:
            exchange = None
        return Response(
            {
                "savings_rates": savings_rates(),
                "exchange_rate": exchange,
                "fees": {
                    "interbank_transfer": _money(settings.INTERBANK_FEE),
                    "transfer_max_amount": _money(settings.TRANSFER_MAX_AMOUNT),
                    "totp_threshold": {
                        c: _money(v) for c, v in settings.TRANSFER_TOTP_THRESHOLD.items()
                    },
                    "card_default_daily_limit": {
                        c: _money(v) for c, v in settings.CARD_DEFAULT_DAILY_LIMIT.items()
                    },
                    "card_max_daily_limit": {
                        c: _money(v) for c, v in settings.CARD_MAX_DAILY_LIMIT.items()
                    },
                },
            }
        )


class ComplaintSerializer(serializers.ModelSerializer):
    accepts_privacy = serializers.BooleanField(write_only=True)

    class Meta:
        model = Complaint
        fields = (
            "type",
            "full_name",
            "document_type",
            "document_number",
            "email",
            "phone",
            "address",
            "product",
            "amount",
            "detail",
            "request",
            "accepts_privacy",
        )
        extra_kwargs = {"amount": {"min_value": Decimal("0.01")}}

    def validate_accepts_privacy(self, value):
        if not value:
            raise serializers.ValidationError(
                "Debes aceptar la política de privacidad para registrar tu reclamo."
            )
        return value

    def validate_full_name(self, value):
        value = " ".join(value.split())
        if len(value) < 5:
            raise serializers.ValidationError("Escribe tu nombre completo.")
        return value

    def validate_phone(self, value):
        value = value.strip()
        if value and not re.fullmatch(r"\+?\d{6,15}", value.replace(" ", "")):
            raise serializers.ValidationError("Escribe un teléfono válido (solo dígitos).")
        return value

    def validate(self, attrs):
        number = attrs.get("document_number", "").strip()
        if attrs.get("document_type") == Complaint.DocumentType.DNI:
            if not re.fullmatch(r"\d{8}", number):
                raise serializers.ValidationError(
                    {"document_number": "El DNI debe tener 8 dígitos."}
                )
        elif not re.fullmatch(r"[A-Za-z0-9]{8,12}", number):
            raise serializers.ValidationError(
                {"document_number": "El carné de extranjería debe tener de 8 a 12 caracteres."}
            )
        attrs["document_number"] = number.upper()
        for field in ("detail", "request", "address"):
            attrs[field] = attrs[field].strip()
        if len(attrs["detail"]) < 20:
            raise serializers.ValidationError(
                {"detail": "Cuéntanos qué pasó con un poco más de detalle."}
            )
        attrs.pop("accepts_privacy")
        return attrs


class ComplaintView(APIView):
    """Registra una hoja del Libro de Reclamaciones. Abierto a cualquier persona."""

    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "complaint"

    def post(self, request):
        serializer = ComplaintSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        complaint = complaints.register(serializer.validated_data, ip_address=client_ip(request))
        return Response(
            {
                "code": complaint.code,
                "type": complaint.type,
                "type_label": complaint.get_type_display(),
                "email": complaint.email,
                "created_at": complaint.created_at,
                "due_date": complaint.due_date,
            },
            status=status.HTTP_201_CREATED,
        )
