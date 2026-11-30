"""Sitio institucional: tasas públicas y Libro de Reclamaciones virtual."""

from datetime import date
from decimal import Decimal

import pytest
from django.core import mail
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuditLog
from apps.backoffice.complaints import add_business_days
from apps.backoffice.models import Complaint
from apps.banking.models import ExchangeRate, SavingsRate

TASAS = reverse("public:rates")
RECLAMOS = reverse("public:complaints")


def _reclamo(**cambios):
    datos = {
        "type": "claim",
        "full_name": "Rosa María Quispe",
        "document_type": "dni",
        "document_number": "45678912",
        "email": "rosa@example.com",
        "phone": "987654321",
        "address": "Av. Arequipa 123, Lima",
        "product": "transfer",
        "amount": "150.00",
        "detail": "Hice una transferencia y el dinero no llegó a la cuenta de destino.",
        "request": "Que me devuelvan el monto o que se complete la transferencia.",
        "accepts_privacy": True,
    }
    datos.update(cambios)
    return datos


@pytest.fixture
def ejecutar_al_confirmar(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.mark.django_db
class TestTasasPublicas:
    def test_sin_sesion_muestra_trea_tipo_de_cambio_y_tarifario(self, settings):
        SavingsRate.objects.all().delete()
        SavingsRate.objects.create(
            currency="PEN", trea=Decimal("4.25"), valid_from=date(2026, 1, 1)
        )
        ExchangeRate.objects.create(
            date=timezone.localdate(), buy=Decimal("3.4000"), sell=Decimal("3.5000")
        )
        settings.INTERBANK_FEE = Decimal("2.50")

        resp = APIClient().get(TASAS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["savings_rates"] == [
            {"currency": "PEN", "trea": "4.25", "valid_from": "2026-01-01"}
        ]
        assert data["exchange_rate"]["buy"] == "3.4000"
        assert data["exchange_rate"]["sell"] == "3.5000"
        assert data["fees"]["interbank_transfer"] == "2.50"
        assert data["fees"]["card_default_daily_limit"] == {"PEN": "2000.00", "USD": "500.00"}

    def test_sin_tipo_de_cambio_vigente_no_falla(self, monkeypatch):
        import requests

        def _sin_red(*args, **kwargs):
            raise requests.ConnectionError("sin red")

        monkeypatch.setattr(requests, "get", _sin_red)
        ExchangeRate.objects.all().delete()
        resp = APIClient().get(TASAS)
        assert resp.status_code == 200
        assert resp.json()["exchange_rate"] is None

    def test_un_token_invalido_no_impide_verlas(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer token-vencido")
        assert client.get(TASAS).status_code == 200


@pytest.mark.django_db
class TestRegistroDeReclamos:
    def test_registra_con_codigo_correlativo_y_plazo_de_respuesta(self, ejecutar_al_confirmar):
        with ejecutar_al_confirmar():
            resp = APIClient().post(RECLAMOS, _reclamo(), format="json", REMOTE_ADDR="198.51.100.4")
        assert resp.status_code == 201, resp.content
        data = resp.json()
        reclamo = Complaint.objects.get()
        assert data["code"] == f"LR-{timezone.localdate():%Y}-{reclamo.pk:06d}"
        assert data["due_date"] == add_business_days(timezone.localdate(), 15).isoformat()
        assert reclamo.status == Complaint.Status.RECEIVED
        assert reclamo.ip_address == "198.51.100.4"
        assert reclamo.amount == Decimal("150.00")

        [constancia] = mail.outbox
        assert constancia.to == ["rosa@example.com"]
        assert data["code"] in constancia.subject
        assert "el dinero no llegó" in constancia.body

    @pytest.mark.parametrize(
        ("cambio", "campo"),
        [
            ({"accepts_privacy": False}, "accepts_privacy"),
            ({"document_number": "1234"}, "document_number"),
            ({"document_type": "ce", "document_number": "AB-12"}, "document_number"),
            ({"email": "no-es-correo"}, "email"),
            ({"phone": "llámame"}, "phone"),
            ({"detail": "Muy corto"}, "detail"),
            ({"type": "denuncia"}, "type"),
            ({"amount": "-5"}, "amount"),
            ({"full_name": "Ana"}, "full_name"),
        ],
    )
    def test_valida_los_datos(self, cambio, campo):
        resp = APIClient().post(RECLAMOS, _reclamo(**cambio), format="json")
        assert resp.status_code == 400
        assert campo in resp.json()
        assert not Complaint.objects.exists()

    def test_el_monto_y_el_telefono_son_opcionales(self):
        datos = _reclamo(type="complaint", product="online", phone="")
        datos.pop("amount")
        resp = APIClient().post(RECLAMOS, datos, format="json")
        assert resp.status_code == 201
        assert Complaint.objects.get().amount is None

    def test_limita_los_envios_por_ip(self, monkeypatch):
        from rest_framework.throttling import ScopedRateThrottle

        # DRF lee las tasas al importar: se parchea la clase y monkeypatch la restaura.
        tasas = {**ScopedRateThrottle.THROTTLE_RATES, "complaint": "2/hour"}
        monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", tasas)
        client = APIClient()
        codigos = [client.post(RECLAMOS, _reclamo(), format="json").status_code for _ in range(3)]
        assert codigos == [201, 201, 429]


def test_dias_habiles_saltan_fines_de_semana():
    viernes = date(2026, 11, 27)
    assert add_business_days(viernes, 1) == date(2026, 11, 30)  # lunes
    assert add_business_days(viernes, 15) == date(2026, 12, 18)


@pytest.mark.django_db
class TestRespuestaDesdeElPanel:
    @pytest.fixture
    def reclamo(self, db):
        from apps.backoffice import complaints

        datos = _reclamo()
        datos.pop("accepts_privacy")
        return complaints.register(datos)

    def _url(self, reclamo):
        return reverse("admin:backoffice_complaint_change", args=[reclamo.pk])

    def test_soporte_responde_una_vez_y_se_envia_por_correo(
        self, soporte, reclamo, ejecutar_al_confirmar
    ):
        respuesta = "Revisamos tu transferencia y ya fue completada. Disculpa la demora."
        with ejecutar_al_confirmar():
            resp = soporte.post(self._url(reclamo), {"response": respuesta})
        assert resp.status_code == 302
        reclamo.refresh_from_db()
        assert reclamo.status == Complaint.Status.ANSWERED
        assert reclamo.responded_by == soporte.user
        assert reclamo.response == respuesta
        assert mail.outbox[-1].to == ["rosa@example.com"]
        assert respuesta in mail.outbox[-1].body
        log = AuditLog.objects.get(action="complaint.responded")
        assert log.user == soporte.user and log.entity_id == reclamo.code

        # Ya respondido, queda de solo lectura: no se reescribe la respuesta.
        soporte.post(self._url(reclamo), {"response": "Otra respuesta distinta y larga."})
        reclamo.refresh_from_db()
        assert reclamo.response == respuesta

    def test_no_se_alteran_los_datos_del_reclamo(self, soporte, reclamo):
        soporte.post(
            self._url(reclamo),
            {"response": "Respuesta suficientemente larga para el cliente.", "detail": "otro"},
        )
        reclamo.refresh_from_db()
        assert reclamo.detail.startswith("Hice una transferencia")

    def test_pide_una_respuesta_completa(self, soporte, reclamo):
        resp = soporte.post(self._url(reclamo), {"response": "Ok."})
        assert resp.status_code == 200
        reclamo.refresh_from_db()
        assert reclamo.status == Complaint.Status.RECEIVED

    def test_supervisor_y_auditor_solo_leen(self, supervisor, auditor, reclamo):
        for client in (supervisor, auditor):
            assert client.get(self._url(reclamo)).status_code == 200
            client.post(self._url(reclamo), {"response": "Respuesta larga de alguien sin permiso."})
        reclamo.refresh_from_db()
        assert reclamo.status == Complaint.Status.RECEIVED

    def test_nadie_crea_ni_borra_hojas_desde_el_panel(self, soporte, reclamo):
        assert soporte.get(reverse("admin:backoffice_complaint_add")).status_code == 403
        borrar = reverse("admin:backoffice_complaint_delete", args=[reclamo.pk])
        assert soporte.post(borrar, {"post": "yes"}).status_code == 403
        assert Complaint.objects.filter(pk=reclamo.pk).exists()
