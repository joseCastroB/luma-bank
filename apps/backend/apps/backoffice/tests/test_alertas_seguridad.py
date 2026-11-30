"""HU20: monitoreo de alertas de seguridad (suplantación facial e intentos fallidos)."""

import csv
import io
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.core import mail
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, LoginAttempt
from apps.backoffice import roles
from apps.backoffice.models import SecurityAlert
from apps.backoffice.tests.conftest import _persona, _sesion

Outcome = LoginAttempt.Outcome
Kind = SecurityAlert.Kind
LISTA = reverse("admin:backoffice_securityalert_changelist")
IP = "203.0.113.7"


def _intento(cliente, outcome, *, ip=IP, identifier=None, hace=None):
    attempt = LoginAttempt(
        user=cliente,
        identifier=identifier or (cliente.email if cliente else "desconocido@example.com"),
        method=LoginAttempt.Method.FACIAL,
        outcome=outcome,
        suspicious=outcome in (Outcome.BAD_LIVENESS, Outcome.LOCKED),
        ip_address=ip,
    )
    if hace is not None:
        attempt.created_at = timezone.now() - hace
    attempt.save()
    return attempt


@pytest.fixture
def oficial(db):
    return _sesion(_persona("oficial@lumabank.test", roles.SECURITY_OFFICER))


@pytest.fixture
def ejecutar_al_confirmar(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.mark.django_db
class TestReglas:
    def test_prueba_de_vida_fallida_es_posible_suplantacion(self, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        alerta = SecurityAlert.objects.get()
        assert alerta.kind == Kind.SPOOFING_LIVENESS
        assert alerta.severity == SecurityAlert.Severity.HIGH
        assert alerta.status == SecurityAlert.Status.OPEN
        assert alerta.user == cliente
        assert alerta.ip_address == IP
        assert "prueba de vida" in alerta.description

    def test_los_repetidos_suman_ocurrencias_en_la_misma_alerta(self, cliente):
        primero = _intento(cliente, Outcome.BAD_LIVENESS)
        ultimo = _intento(cliente, Outcome.BAD_LIVENESS)
        alerta = SecurityAlert.objects.get()
        assert alerta.occurrences == 2
        assert alerta.first_seen_at == primero.created_at
        assert alerta.last_attempt == ultimo

    def test_fuera_de_la_ventana_o_ya_atendida_abre_otra(self, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS, hace=timedelta(hours=1))
        _intento(cliente, Outcome.BAD_LIVENESS)
        assert SecurityAlert.objects.count() == 2
        SecurityAlert.objects.update(status=SecurityAlert.Status.ATTENDED)
        _intento(cliente, Outcome.BAD_LIVENESS)
        assert SecurityAlert.objects.filter(status=SecurityAlert.Status.OPEN).count() == 1

    def test_rostro_que_no_coincide_repetidamente(self, cliente, settings):
        settings.SECURITY_FACE_MISMATCH_THRESHOLD = 3
        _intento(cliente, Outcome.BAD_FACE)
        _intento(cliente, Outcome.BAD_FACE)
        assert not SecurityAlert.objects.filter(kind=Kind.SPOOFING_FACE).exists()
        _intento(cliente, Outcome.BAD_FACE)
        alerta = SecurityAlert.objects.get(kind=Kind.SPOOFING_FACE)
        assert alerta.severity == SecurityAlert.Severity.HIGH
        assert alerta.description.startswith("3 rostros que no coinciden")

    def test_cuenta_bloqueada_es_media(self, cliente):
        _intento(cliente, Outcome.LOCKED)
        alerta = SecurityAlert.objects.get()
        assert alerta.kind == Kind.ACCOUNT_LOCKED
        assert alerta.severity == SecurityAlert.Severity.MEDIUM

    def test_fuerza_bruta_por_cantidad_desde_una_ip(self, cliente, settings):
        settings.SECURITY_IP_FAILURE_THRESHOLD = 4
        for _ in range(3):
            _intento(cliente, Outcome.BAD_PASSWORD)
        assert not SecurityAlert.objects.filter(kind=Kind.BRUTE_FORCE).exists()
        _intento(cliente, Outcome.BAD_PASSWORD)
        alerta = SecurityAlert.objects.get(kind=Kind.BRUTE_FORCE)
        assert alerta.ip_address == IP
        assert alerta.user is None

    def test_fuerza_bruta_contra_varias_cuentas(self, db, settings):
        settings.SECURITY_IP_TARGETS_THRESHOLD = 3
        for i in range(3):
            _intento(None, Outcome.UNKNOWN_USER, identifier=f"victima{i}@example.com")
        alerta = SecurityAlert.objects.get(kind=Kind.BRUTE_FORCE)
        assert "contra 3 cuenta(s)" in alerta.description

    def test_otras_ips_no_suman(self, cliente, settings):
        settings.SECURITY_IP_FAILURE_THRESHOLD = 3
        _intento(cliente, Outcome.BAD_PASSWORD, ip="198.51.100.1")
        _intento(cliente, Outcome.BAD_PASSWORD, ip="198.51.100.2")
        _intento(cliente, Outcome.BAD_PASSWORD, ip="198.51.100.3")
        assert not SecurityAlert.objects.filter(kind=Kind.BRUTE_FORCE).exists()

    def test_un_ingreso_correcto_no_alerta(self, cliente):
        _intento(cliente, Outcome.SUCCESS)
        assert not SecurityAlert.objects.exists()


@pytest.mark.django_db
class TestDesdeElLogin:
    """Dado un intento de suplantación, cuando ocurre, se genera una alerta visible."""

    def test_login_facial_sin_prueba_de_vida_genera_la_alerta_en_el_panel(self, cliente, oficial):
        resp = APIClient().post(
            reverse("accounts:login-facial"),
            {
                "identifier": cliente.email,
                "face_descriptor": [0.01] * 128,
                "liveness": {"passed": False, "checks": []},
            },
            format="json",
            REMOTE_ADDR=IP,
        )
        assert resp.status_code == 400
        alerta = SecurityAlert.objects.get()
        assert alerta.kind == Kind.SPOOFING_LIVENESS
        assert alerta.ip_address == IP

        panel = oficial.get(LISTA)
        assert panel.status_code == 200
        html = panel.content.decode()
        assert "posible suplantación: falló la prueba de vida" in html
        assert cliente.email in html


@pytest.mark.django_db
class TestAvisoAlOficial:
    def test_una_alerta_alta_nueva_avisa_por_correo(self, cliente, oficial, ejecutar_al_confirmar):
        with ejecutar_al_confirmar():
            _intento(cliente, Outcome.BAD_LIVENESS)
        [correo] = mail.outbox
        assert correo.to == ["oficial@lumabank.test"]
        assert "Alerta alta" in correo.subject
        assert "suplantación" in correo.subject

    def test_las_repeticiones_y_las_medias_no_inundan_el_correo(
        self, cliente, oficial, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            _intento(cliente, Outcome.BAD_LIVENESS)
            _intento(cliente, Outcome.BAD_LIVENESS)
            _intento(cliente, Outcome.LOCKED)
        assert len(mail.outbox) == 1

    def test_sin_oficiales_no_se_envia_nada(self, cliente, ejecutar_al_confirmar):
        with ejecutar_al_confirmar():
            _intento(cliente, Outcome.BAD_LIVENESS)
        assert mail.outbox == []


@pytest.mark.django_db
class TestPanel:
    def _acciones(self, client):
        formulario = client.get(LISTA).context["action_form"]
        return set() if formulario is None else {n for n, _ in formulario.fields["action"].choices}

    def test_quien_ve_el_monitoreo(self, oficial, auditor, soporte, supervisor):
        assert oficial.get(LISTA).status_code == 200
        assert auditor.get(LISTA).status_code == 200
        assert soporte.get(LISTA).status_code == 403
        assert supervisor.get(LISTA).status_code == 403

    def test_solo_el_oficial_atiende_y_exporta(self, oficial, auditor, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        assert {"marcar_atendidas", "exportar_csv"} <= self._acciones(oficial)
        assert self._acciones(auditor).isdisjoint({"marcar_atendidas", "exportar_csv"})

    def test_resumen_de_alertas_abiertas(self, oficial, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        _intento(cliente, Outcome.LOCKED)
        resumen = oficial.get(LISTA).context["alert_summary"]
        assert resumen == {"open_high": 1, "open_medium": 1, "last_24h": 2, "spoofing_open": 1}

    def test_nadie_crea_edita_ni_borra_alertas(self, oficial, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        alerta = SecurityAlert.objects.get()
        assert oficial.get(reverse("admin:backoffice_securityalert_add")).status_code == 403
        borrar = reverse("admin:backoffice_securityalert_delete", args=[alerta.pk])
        assert oficial.post(borrar, {"post": "yes"}).status_code == 403
        assert SecurityAlert.objects.filter(pk=alerta.pk).exists()

    def test_marcar_atendida_queda_en_la_bitacora(self, oficial, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        alerta = SecurityAlert.objects.get()
        resp = oficial.post(
            LISTA, {"action": "marcar_atendidas", "_selected_action": [alerta.pk]}, follow=True
        )
        assert "Alertas atendidas: 1." in resp.content.decode()
        alerta.refresh_from_db()
        assert alerta.status == SecurityAlert.Status.ATTENDED
        assert alerta.handled_by == oficial.user
        log = AuditLog.objects.get(action="security.alert_attended")
        assert log.user == oficial.user and log.entity_id == str(alerta.pk)


@pytest.mark.django_db
class TestReporte:
    """Dado un conjunto de alertas, al exportarlas se genera un reporte descargable."""

    def _exportar(self, client, *alertas):
        return client.post(
            LISTA, {"action": "exportar_csv", "_selected_action": [a.pk for a in alertas]}
        )

    def test_exporta_un_csv_con_las_alertas_elegidas(self, oficial, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        _intento(cliente, Outcome.LOCKED)
        alertas = list(SecurityAlert.objects.order_by("pk"))

        resp = self._exportar(oficial, *alertas)
        assert resp.status_code == 200
        assert resp["Content-Type"] == "text/csv; charset=utf-8"
        assert resp["Content-Disposition"].startswith('attachment; filename="alertas-seguridad-')
        texto = resp.content.decode("utf-8")
        assert texto.startswith("﻿")

        filas = list(csv.reader(io.StringIO(texto.lstrip("﻿"))))
        assert filas[0][:6] == ["ID", "Primera vez", "Última vez", "Tipo", "Severidad", "Estado"]
        assert len(filas) == 3
        tipos = {fila[3] for fila in filas[1:]}
        assert tipos == {
            "posible suplantación: falló la prueba de vida",
            "cuenta bloqueada por intentos fallidos",
        }
        assert all(fila[6] == cliente.email for fila in filas[1:])

    def test_la_exportacion_queda_en_la_bitacora(self, oficial, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        alerta = SecurityAlert.objects.get()
        self._exportar(oficial, alerta)
        log = AuditLog.objects.get(action="security.alerts_exported")
        assert log.user == oficial.user
        assert log.metadata == {"count": 1, "ids": [alerta.pk]}

    def test_el_auditor_no_exporta_aunque_fuerce_la_peticion(self, auditor, cliente):
        _intento(cliente, Outcome.BAD_LIVENESS)
        resp = self._exportar(auditor, SecurityAlert.objects.get())
        assert resp.get("Content-Type", "").startswith("text/html")
        assert not AuditLog.objects.filter(action="security.alerts_exported").exists()


@pytest.mark.django_db
def test_el_rol_de_oficial_existe_con_sus_permisos():
    grupo = Group.objects.get(name=roles.SECURITY_OFFICER)
    codigos = set(grupo.permissions.values_list("codename", flat=True))
    assert codigos == {
        "view_user",
        "view_loginattempt",
        "view_securityalert",
        "attend_securityalert",
        "export_securityalert",
    }
