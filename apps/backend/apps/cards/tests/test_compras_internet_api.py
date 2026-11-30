"""HU16: control de compras por internet de la tarjeta de débito virtual."""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.banking.models import Account, Transaction
from apps.cards.models import Card, CardTransaction


def _compras_internet(api, tarjeta, enabled):
    return api.post(
        reverse("cards:card-online-purchases", args=[tarjeta.pk]),
        {"enabled": enabled},
        format="json",
    )


def _comprar(api, tarjeta, *, online, monto="50.00", comercio="Tienda Online"):
    return api.post(
        reverse("cards:card-purchases", args=[tarjeta.pk]),
        {"merchant": comercio, "amount": monto, "online": online},
        format="json",
    )


def _saldo(cuenta):
    return Account.objects.get(pk=cuenta.pk).balance


@pytest.mark.django_db
class TestInterruptor:
    def test_la_tarjeta_nace_con_compras_por_internet_activas(self, api, tarjeta):
        resp = api.get(reverse("cards:card-detail", args=[tarjeta.pk]))
        assert resp.json()["online_purchases_enabled"] is True

    def test_desactiva_y_reactiva(self, api, cliente, tarjeta):
        resp = _compras_internet(api, tarjeta, False)
        assert resp.status_code == 200
        assert resp.json()["online_purchases_enabled"] is False
        tarjeta.refresh_from_db()
        assert tarjeta.online_purchases_enabled is False

        resp = _compras_internet(api, tarjeta, True)
        assert resp.json()["online_purchases_enabled"] is True
        acciones = list(
            AuditLog.objects.filter(user=cliente, action__startswith="card.online_purchases")
            .order_by("pk")
            .values_list("action", flat=True)
        )
        assert acciones == ["card.online_purchases_off", "card.online_purchases_on"]

    def test_no_cambia_una_tarjeta_ajena(self, api, tarjeta_ajena):
        assert _compras_internet(api, tarjeta_ajena, False).status_code == 404
        tarjeta_ajena.refresh_from_db()
        assert tarjeta_ajena.online_purchases_enabled is True

    def test_una_tarjeta_vencida_no_cambia(self, api, tarjeta):
        tarjeta.expiry_year = timezone.localdate().year - 1
        tarjeta.save(update_fields=["expiry_year"])
        resp = _compras_internet(api, tarjeta, False)
        assert resp.status_code == 409
        assert resp.json()["code"] == "card_inactive"

    def test_se_puede_configurar_con_la_tarjeta_congelada(self, api, tarjeta):
        tarjeta.status = Card.Status.FROZEN
        tarjeta.save(update_fields=["status"])
        assert _compras_internet(api, tarjeta, False).status_code == 200

    @pytest.mark.parametrize("datos", [{}, {"enabled": "quizás"}])
    def test_enabled_es_obligatorio_y_booleano(self, api, tarjeta, datos):
        resp = api.post(
            reverse("cards:card-online-purchases", args=[tarjeta.pk]), datos, format="json"
        )
        assert resp.status_code == 400


@pytest.mark.django_db
class TestCompras:
    """Dado que desactivo las compras por internet, una compra en línea es rechazada."""

    def test_desactivadas_rechaza_la_compra_en_linea(self, api, cliente, tarjeta, cuenta_pen):
        _compras_internet(api, tarjeta, False)

        resp = _comprar(api, tarjeta, online=True)
        assert resp.status_code == 201
        data = resp.json()
        assert data["approved"] is False
        assert data["online"] is True
        assert data["decline_reason"] == "online_purchases_disabled"
        assert "por internet" in data["decline_message"]

        assert _saldo(cuenta_pen) == Decimal("1000.00")
        assert not Transaction.objects.exists()
        consumo = CardTransaction.objects.get()
        assert consumo.is_online is True
        assert consumo.status == CardTransaction.Status.DECLINED
        log = AuditLog.objects.get(user=cliente, action="card.purchase_declined")
        assert log.metadata["online"] is True
        assert log.metadata["reason"] == "online_purchases_disabled"

    def test_desactivadas_no_afecta_las_compras_presenciales(self, api, tarjeta, cuenta_pen):
        _compras_internet(api, tarjeta, False)
        resp = _comprar(api, tarjeta, online=False, comercio="Bodega")
        assert resp.json()["approved"] is True
        assert resp.json()["online"] is False
        assert _saldo(cuenta_pen) == Decimal("950.00")

    def test_activas_aprueba_la_compra_en_linea(self, api, tarjeta, cuenta_pen):
        resp = _comprar(api, tarjeta, online=True)
        assert resp.json()["approved"] is True
        assert _saldo(cuenta_pen) == Decimal("950.00")
        tx = Transaction.objects.get(operation_code=resp.json()["operation_code"])
        assert tx.concept.startswith("Compra por internet ****")

    def test_al_reactivarlas_vuelve_a_aprobar(self, api, tarjeta):
        _compras_internet(api, tarjeta, False)
        assert _comprar(api, tarjeta, online=True).json()["approved"] is False
        _compras_internet(api, tarjeta, True)
        assert _comprar(api, tarjeta, online=True).json()["approved"] is True

    def test_congelada_tiene_prioridad_sobre_el_canal(self, api, tarjeta):
        _compras_internet(api, tarjeta, False)
        tarjeta.status = Card.Status.FROZEN
        tarjeta.save(update_fields=["status"])
        assert _comprar(api, tarjeta, online=True).json()["decline_reason"] == "card_frozen"

    def test_el_rechazo_por_canal_no_consume_limite(self, api, tarjeta):
        tarjeta.daily_limit = Decimal("50.00")
        tarjeta.save(update_fields=["daily_limit"])
        _compras_internet(api, tarjeta, False)
        _comprar(api, tarjeta, online=True, monto="50.00")
        assert _comprar(api, tarjeta, online=False, monto="50.00").json()["approved"] is True

    def test_sin_canal_la_compra_es_presencial(self, api, tarjeta):
        _compras_internet(api, tarjeta, False)
        resp = api.post(
            reverse("cards:card-purchases", args=[tarjeta.pk]),
            {"merchant": "Bodega", "amount": "10.00"},
            format="json",
        )
        assert resp.json()["online"] is False
        assert resp.json()["approved"] is True

    def test_el_listado_indica_el_canal(self, api, tarjeta):
        _comprar(api, tarjeta, online=True, comercio="En línea")
        _comprar(api, tarjeta, online=False, comercio="Presencial")
        compras = api.get(reverse("cards:card-purchases", args=[tarjeta.pk])).json()["purchases"]
        assert [(c["merchant"], c["online"]) for c in compras] == [
            ("Presencial", False),
            ("En línea", True),
        ]
