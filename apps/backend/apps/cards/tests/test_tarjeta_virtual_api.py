"""HU15: gestión de la tarjeta de débito virtual (congelamiento y límite diario)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.banking.models import Account, Transaction
from apps.cards.models import Card, CardTransaction


def _emitir(api, cuenta):
    return api.post(reverse("cards:cards"), {"account_number": cuenta.number}, format="json")


def _congelar(api, tarjeta, frozen=True):
    return api.post(
        reverse("cards:card-freeze", args=[tarjeta.pk]), {"frozen": frozen}, format="json"
    )


def _limite(api, tarjeta, limite):
    return api.put(
        reverse("cards:card-daily-limit", args=[tarjeta.pk]),
        {"daily_limit": limite},
        format="json",
    )


def _comprar(api, tarjeta, monto="100.00", comercio="Librería Central"):
    return api.post(
        reverse("cards:card-purchases", args=[tarjeta.pk]),
        {"merchant": comercio, "amount": monto},
        format="json",
    )


def _saldo(cuenta):
    return Account.objects.get(pk=cuenta.pk).balance


@pytest.mark.django_db
class TestEmision:
    def test_emite_una_tarjeta_virtual_sin_guardar_el_numero(self, api, cliente, cuenta_pen):
        resp = _emitir(api, cuenta_pen)
        assert resp.status_code == 201, resp.content
        data = resp.json()
        assert data["status"] == "active"
        assert data["frozen"] is False
        assert data["kind"] == "debit"
        assert data["account_number"] == cuenta_pen.number
        assert data["daily_limit"] == "2000.00"
        assert data["holder_name"] == "ANA PÉREZ"
        assert len(data["last4"]) == 4 and data["last4"].isdigit()
        assert "token" not in data

        card = Card.objects.get()
        assert card.token.startswith("tok_")
        assert card.expiry_year == timezone.localdate().year + 5
        assert AuditLog.objects.filter(user=cliente, action="card.issue").count() == 1

    def test_la_cuenta_en_dolares_usa_su_propio_limite(self, api, cuenta_usd):
        resp = _emitir(api, cuenta_usd)
        assert resp.status_code == 201
        assert resp.json()["currency"] == "USD"
        assert resp.json()["daily_limit"] == "500.00"

    def test_una_sola_tarjeta_vigente_por_cuenta(self, api, cuenta_pen, tarjeta):
        resp = _emitir(api, cuenta_pen)
        assert resp.status_code == 409
        assert resp.json()["code"] == "card_exists"

    def test_no_emite_sobre_una_cuenta_ajena(self, api, cuenta_ajena):
        resp = _emitir(api, cuenta_ajena)
        assert resp.status_code == 404
        assert not Card.objects.exists()

    def test_exige_identidad_verificada(self, api, cliente, cuenta_pen):
        cliente.is_identity_verified = False
        cliente.save(update_fields=["is_identity_verified"])
        resp = _emitir(api, cuenta_pen)
        assert resp.status_code == 403
        assert resp.json()["code"] == "identity_not_verified"

    def test_solo_lista_mis_tarjetas(self, api, tarjeta, tarjeta_ajena):
        resp = api.get(reverse("cards:cards"))
        assert resp.status_code == 200
        assert [c["id"] for c in resp.json()["cards"]] == [tarjeta.pk]

    def test_requiere_sesion(self, tarjeta):
        from rest_framework.test import APIClient

        resp = APIClient().get(reverse("cards:cards"))
        assert resp.status_code == 401


@pytest.mark.django_db
class TestCongelamiento:
    """Dado que activo el congelamiento, la tarjeta rechaza todo consumo hasta descongelarla."""

    def test_congelada_rechaza_cualquier_consumo(self, api, cliente, tarjeta, cuenta_pen):
        resp = _congelar(api, tarjeta)
        assert resp.status_code == 200
        assert resp.json()["frozen"] is True
        assert resp.json()["status_label"] == "congelada"

        resp = _comprar(api, tarjeta, monto="1.00")
        assert resp.status_code == 201
        assert resp.json()["approved"] is False
        assert resp.json()["decline_reason"] == "card_frozen"
        assert "congelada" in resp.json()["decline_message"]

        assert _saldo(cuenta_pen) == Decimal("1000.00")
        assert not Transaction.objects.exists()
        consumo = CardTransaction.objects.get()
        assert consumo.status == CardTransaction.Status.DECLINED
        assert consumo.authorization_code is None
        assert AuditLog.objects.filter(user=cliente, action="card.freeze").count() == 1
        assert AuditLog.objects.filter(user=cliente, action="card.purchase_declined").count() == 1

    def test_al_descongelar_vuelve_a_aceptar_consumos(self, api, cliente, tarjeta, cuenta_pen):
        _congelar(api, tarjeta)
        resp = _congelar(api, tarjeta, frozen=False)
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"

        resp = _comprar(api, tarjeta, monto="100.00")
        assert resp.json()["approved"] is True
        assert _saldo(cuenta_pen) == Decimal("900.00")
        assert AuditLog.objects.filter(user=cliente, action="card.unfreeze").count() == 1

    def test_no_congela_una_tarjeta_ajena(self, api, tarjeta_ajena):
        resp = _congelar(api, tarjeta_ajena)
        assert resp.status_code == 404
        tarjeta_ajena.refresh_from_db()
        assert tarjeta_ajena.status == Card.Status.ACTIVE

    def test_una_tarjeta_vencida_no_se_descongela(self, api, tarjeta):
        tarjeta.expiry_year = timezone.localdate().year - 1
        tarjeta.status = Card.Status.FROZEN
        tarjeta.save(update_fields=["expiry_year", "status"])
        resp = _congelar(api, tarjeta, frozen=False)
        assert resp.status_code == 409
        assert resp.json()["code"] == "card_inactive"

    def test_frozen_es_obligatorio(self, api, tarjeta):
        resp = api.post(reverse("cards:card-freeze", args=[tarjeta.pk]), {}, format="json")
        assert resp.status_code == 400


@pytest.mark.django_db
class TestLimiteDiario:
    """Dado un nuevo límite diario, las compras que lo excedan se rechazan automáticamente."""

    def test_rechaza_lo_que_excede_el_limite_del_dia(self, api, cliente, tarjeta, cuenta_pen):
        resp = _limite(api, tarjeta, "300.00")
        assert resp.status_code == 200
        assert resp.json()["daily_limit"] == "300.00"
        log = AuditLog.objects.get(user=cliente, action="card.daily_limit")
        assert log.metadata == {"previous": "2000.00", "current": "300.00"}

        assert _comprar(api, tarjeta, monto="200.00").json()["approved"] is True
        rechazada = _comprar(api, tarjeta, monto="150.00").json()
        assert rechazada["approved"] is False
        assert rechazada["decline_reason"] == "daily_limit_exceeded"
        # Lo que aún cabe en el límite sí se aprueba (el tope es inclusivo).
        assert _comprar(api, tarjeta, monto="100.00").json()["approved"] is True

        assert _saldo(cuenta_pen) == Decimal("700.00")
        data = api.get(reverse("cards:card-detail", args=[tarjeta.pk])).json()
        assert data["spent_today"] == "300.00"
        assert data["available_today"] == "0.00"

    def test_una_compra_sola_por_encima_del_limite(self, api, tarjeta, cuenta_pen):
        _limite(api, tarjeta, "50.00")
        resp = _comprar(api, tarjeta, monto="50.01")
        assert resp.json()["decline_reason"] == "daily_limit_exceeded"
        assert _saldo(cuenta_pen) == Decimal("1000.00")

    def test_limite_cero_bloquea_todos_los_consumos(self, api, tarjeta):
        assert _limite(api, tarjeta, "0").status_code == 200
        assert _comprar(api, tarjeta, monto="0.01").json()["approved"] is False

    def test_los_consumos_de_ayer_no_cuentan(self, api, tarjeta):
        _limite(api, tarjeta, "100.00")
        ayer = CardTransaction.objects.create(
            card=tarjeta,
            merchant="Ayer",
            amount=Decimal("100.00"),
            status=CardTransaction.Status.SETTLED,
        )
        CardTransaction.objects.filter(pk=ayer.pk).update(
            created_at=timezone.now() - timedelta(days=1)
        )
        assert _comprar(api, tarjeta, monto="100.00").json()["approved"] is True

    def test_los_rechazos_no_consumen_limite(self, api, tarjeta):
        _limite(api, tarjeta, "100.00")
        _congelar(api, tarjeta)
        _comprar(api, tarjeta, monto="100.00")
        _congelar(api, tarjeta, frozen=False)
        assert _comprar(api, tarjeta, monto="100.00").json()["approved"] is True

    def test_no_supera_el_tope_del_banco(self, api, tarjeta):
        resp = _limite(api, tarjeta, "10000.01")
        assert resp.status_code == 400
        assert resp.json()["code"] == "limit_too_high"
        tarjeta.refresh_from_db()
        assert tarjeta.daily_limit == Decimal("2000.00")

    @pytest.mark.parametrize("valor", ["-1", "abc", "1.001"])
    def test_rechaza_limites_invalidos(self, api, tarjeta, valor):
        assert _limite(api, tarjeta, valor).status_code == 400

    def test_no_cambia_el_limite_de_una_tarjeta_ajena(self, api, tarjeta_ajena):
        assert _limite(api, tarjeta_ajena, "10.00").status_code == 404


@pytest.mark.django_db
class TestConsumos:
    def test_compra_aprobada_se_carga_a_la_cuenta(self, api, tarjeta, cuenta_pen):
        resp = _comprar(api, tarjeta, monto="120.50", comercio="Cine Estrella")
        assert resp.status_code == 201
        data = resp.json()
        assert data["approved"] is True
        assert data["status"] == "settled"
        assert len(data["authorization_code"]) == 6

        tx = Transaction.objects.get(operation_code=data["operation_code"])
        assert tx.kind == Transaction.Kind.CARD_PURCHASE
        assert tx.source_account_id == cuenta_pen.pk
        assert tx.source_balance_after == Decimal("879.50")
        assert f"****{tarjeta.last4}" in tx.concept and "Cine Estrella" in tx.concept

        historial = api.get(reverse("banking:account-transactions", args=[cuenta_pen.number]))
        assert historial.json()["results"][0]["kind"] == "card_purchase"

    def test_saldo_insuficiente_rechaza_sin_mover_dinero(self, api, tarjeta, cuenta_pen):
        resp = _comprar(api, tarjeta, monto="1000.01")
        assert resp.json()["approved"] is False
        assert resp.json()["decline_reason"] == "insufficient_funds"
        assert _saldo(cuenta_pen) == Decimal("1000.00")
        assert not Transaction.objects.exists()
        assert CardTransaction.objects.get().status == CardTransaction.Status.DECLINED

    def test_cuenta_congelada_rechaza_el_consumo(self, api, tarjeta, cuenta_pen):
        Account.objects.filter(pk=cuenta_pen.pk).update(status=Account.Status.FROZEN)
        assert _comprar(api, tarjeta).json()["decline_reason"] == "account_inactive"

    def test_tarjeta_vencida_rechaza_el_consumo(self, api, tarjeta):
        tarjeta.expiry_year = timezone.localdate().year - 1
        tarjeta.save(update_fields=["expiry_year"])
        assert _comprar(api, tarjeta).json()["decline_reason"] == "card_expired"
        detalle = api.get(reverse("cards:card-detail", args=[tarjeta.pk])).json()
        assert detalle["status"] == "expired"

    def test_lista_consumos_aprobados_y_rechazados(self, api, tarjeta):
        _comprar(api, tarjeta, monto="10.00", comercio="Primero")
        _congelar(api, tarjeta)
        _comprar(api, tarjeta, monto="20.00", comercio="Segundo")

        resp = api.get(reverse("cards:card-purchases", args=[tarjeta.pk]))
        assert resp.status_code == 200
        compras = resp.json()["purchases"]
        assert [c["merchant"] for c in compras] == ["Segundo", "Primero"]
        assert compras[0]["approved"] is False and compras[0]["decline_message"]
        assert compras[1]["approved"] is True and compras[1]["operation_code"]

    def test_no_compra_con_una_tarjeta_ajena(self, api, tarjeta_ajena, cuenta_ajena):
        assert _comprar(api, tarjeta_ajena).status_code == 404
        assert api.get(reverse("cards:card-purchases", args=[tarjeta_ajena.pk])).status_code == 404

    @pytest.mark.parametrize(
        "datos",
        [{"merchant": "", "amount": "10.00"}, {"merchant": "X", "amount": "0"}, {"amount": "1"}],
    )
    def test_valida_la_compra(self, api, tarjeta, datos):
        resp = api.post(reverse("cards:card-purchases", args=[tarjeta.pk]), datos, format="json")
        assert resp.status_code == 400

    def test_simulador_apagado(self, api, tarjeta, settings):
        settings.CARD_PURCHASE_SIMULATOR_ENABLED = False
        resp = _comprar(api, tarjeta)
        assert resp.status_code == 404
        assert not CardTransaction.objects.exists()
