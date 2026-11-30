"""HU19: panel con segregación de funciones (cuatro ojos) y auditoría inalterable."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import AuditLog
from apps.accounts.services import auth
from apps.backoffice import roles
from apps.backoffice.models import AdminRequest
from apps.banking.models import Account
from apps.cards.models import Card

ADD = reverse("admin:backoffice_adminrequest_add")
LISTA = reverse("admin:backoffice_adminrequest_changelist")


def _solicitar(client, accion, cliente, *, cuenta=None, tarjeta=None, motivo="Pedido del cliente"):
    datos = {"action": accion, "client": cliente.pk, "reason": motivo}
    if cuenta:
        datos["account"] = cuenta.pk
    if tarjeta:
        datos["card"] = tarjeta.pk
    return client.post(ADD, datos, follow=True)


def _revisar(client, accion, *solicitudes):
    return client.post(
        LISTA,
        {"action": accion, "_selected_action": [s.pk for s in solicitudes]},
        follow=True,
    )


def _bloquear(cliente):
    from datetime import timedelta

    from django.utils import timezone

    cliente.locked_until = timezone.now() + timedelta(minutes=30)
    cliente.failed_login_attempts = 5
    cliente.save(update_fields=["locked_until", "failed_login_attempts"])


@pytest.mark.django_db
class TestRoles:
    def test_existen_los_tres_roles_con_sus_permisos(self):
        for nombre, permisos in roles.ROLES.items():
            grupo = Group.objects.get(name=nombre)
            asignados = {
                f"{p.content_type.app_label}.{p.codename}" for p in grupo.permissions.all()
            }
            assert asignados == set(permisos)

    def test_una_base_con_content_types_viejos_no_rompe_la_sincronizacion(self):
        """Pasó en Supabase: un modelo ya renombrado dejó otro permiso `view_user` en accounts."""
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType

        viejo = ContentType.objects.create(app_label="accounts", model="usuario_antiguo")
        Permission.objects.create(content_type=viejo, codename="view_user", name="viejo")

        roles.sync_roles()

        grupo = Group.objects.get(name=roles.SUPPORT)
        ver_usuarios = grupo.permissions.get(codename="view_user")
        assert ver_usuarios.content_type.model == "user"

    def test_un_permiso_inexistente_no_deja_roles_a_medias(self, monkeypatch):
        from django.contrib.auth.models import Permission

        Group.objects.all().delete()
        monkeypatch.setitem(roles.ROLES, "Rol roto", ["accounts.view_no_existe"])
        with pytest.raises(Permission.DoesNotExist):
            roles.sync_roles()
        assert not Group.objects.exists()

    def test_la_sincronizacion_quita_permisos_de_mas(self):
        from django.contrib.auth.models import Permission

        grupo = Group.objects.get(name=roles.SUPPORT)
        grupo.permissions.add(Permission.objects.get(codename="approve_adminrequest"))
        roles.sync_roles()
        assert not grupo.permissions.filter(codename="approve_adminrequest").exists()


@pytest.mark.django_db
class TestCadaRolVeSoloLoSuyo:
    """Dado un rol administrativo, al entrar al panel solo ve las funciones de su rol."""

    def _modulos(self, client):
        resp = client.get(reverse("admin:index"))
        assert resp.status_code == 200
        return {m["object_name"] for app in resp.context["app_list"] for m in app["models"]}

    def test_soporte(self, soporte):
        assert self._modulos(soporte) == {
            "User",
            "LoginAttempt",
            "Account",
            "Transaction",
            "Card",
            "AdminRequest",
            "Complaint",
        }

    def test_supervisor(self, supervisor):
        assert self._modulos(supervisor) == {
            "User",
            "LoginAttempt",
            "Account",
            "Transaction",
            "Card",
            "AdminRequest",
            "Complaint",
        }

    def test_auditor(self, auditor):
        assert self._modulos(auditor) == {
            "User",
            "LoginAttempt",
            "AuditLog",
            "AdminRequest",
            "SecurityAlert",
            "Complaint",
        }

    def test_oficial_de_seguridad(self, db):
        from apps.backoffice.tests.conftest import _persona, _sesion

        oficial = _sesion(_persona("oficial@lumabank.test", roles.SECURITY_OFFICER))
        assert self._modulos(oficial) == {"User", "LoginAttempt", "SecurityAlert"}

    def test_solo_soporte_puede_proponer(self, soporte, supervisor, auditor):
        assert soporte.get(ADD).status_code == 200
        assert supervisor.get(ADD).status_code == 403
        assert auditor.get(ADD).status_code == 403

    def test_solo_supervisor_ve_aprobar_y_rechazar(self, soporte, supervisor, auditor):
        def acciones(client):
            resp = client.get(LISTA)
            assert resp.status_code == 200
            formulario = resp.context["action_form"]  # None si el rol no tiene acciones.
            if formulario is None:
                return set()
            return {nombre for nombre, _ in formulario.fields["action"].choices}

        assert {"aprobar", "rechazar"} <= acciones(supervisor)
        assert "aprobar" not in acciones(soporte)
        assert "aprobar" not in acciones(auditor)

    def test_solo_el_auditor_ve_la_bitacora(self, soporte, supervisor, auditor):
        url = reverse("admin:accounts_auditlog_changelist")
        assert auditor.get(url).status_code == 200
        assert soporte.get(url).status_code == 403
        assert supervisor.get(url).status_code == 403

    def test_nadie_edita_clientes_ni_ve_credenciales(self, soporte, cliente):
        resp = soporte.get(reverse("admin:accounts_user_change", args=[cliente.pk]))
        assert resp.status_code == 200
        html = resp.content.decode()
        assert 'name="is_active"' not in html  # Solo lectura.
        assert "totp_secret" not in html and "pbkdf2" not in html
        assert "41234567" in html  # Sí ve los datos del cliente.

    def test_un_cliente_no_entra_al_panel(self, cliente):
        from django.test import Client

        client = Client()
        client.force_login(cliente)
        assert client.get(reverse("admin:index")).status_code == 302


@pytest.mark.django_db
class TestCuatroOjos:
    def test_soporte_propone_y_queda_pendiente(self, soporte, cliente, cuenta):
        resp = _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta, motivo="Fraude")
        assert resp.status_code == 200
        solicitud = AdminRequest.objects.get()
        assert solicitud.status == AdminRequest.Status.PENDING
        assert solicitud.requested_by == soporte.user
        assert Account.objects.get(pk=cuenta.pk).status == Account.Status.ACTIVE

    def test_supervisor_aprueba_y_se_ejecuta(self, soporte, supervisor, cliente, cuenta):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        solicitud = AdminRequest.objects.get()
        resp = _revisar(supervisor, "aprobar", solicitud)
        assert "Solicitudes aprobadas: 1." in resp.content.decode()

        solicitud.refresh_from_db()
        assert solicitud.status == AdminRequest.Status.APPROVED
        assert solicitud.reviewed_by == supervisor.user
        assert "congelada" in solicitud.result
        assert Account.objects.get(pk=cuenta.pk).status == Account.Status.FROZEN

    def test_nadie_aprueba_su_propia_solicitud_ni_el_superusuario(self, superusuario, cliente):
        _bloquear(cliente)
        _solicitar(superusuario, "unlock_access", cliente)
        solicitud = AdminRequest.objects.get()
        resp = _revisar(superusuario, "aprobar", solicitud)
        assert "principio de cuatro ojos" in resp.content.decode()
        solicitud.refresh_from_db()
        assert solicitud.status == AdminRequest.Status.PENDING
        cliente.refresh_from_db()
        assert auth.is_locked(cliente)

    def test_la_base_tambien_impide_revisar_lo_propio(self, soporte, cliente):
        from django.db import IntegrityError, transaction

        _bloquear(cliente)
        _solicitar(soporte, "unlock_access", cliente)
        with pytest.raises(IntegrityError), transaction.atomic():
            AdminRequest.objects.update(reviewed_by=soporte.user)

    def test_soporte_no_puede_aprobar_aunque_fuerce_la_peticion(
        self, soporte, otro_soporte, cliente, cuenta
    ):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        _revisar(otro_soporte, "aprobar", AdminRequest.objects.get())
        assert AdminRequest.objects.get().status == AdminRequest.Status.PENDING
        assert Account.objects.get(pk=cuenta.pk).status == Account.Status.ACTIVE

    def test_rechazar_no_ejecuta_nada(self, soporte, supervisor, cliente, cuenta):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        solicitud = AdminRequest.objects.get()
        _revisar(supervisor, "rechazar", solicitud)
        solicitud.refresh_from_db()
        assert solicitud.status == AdminRequest.Status.REJECTED
        assert Account.objects.get(pk=cuenta.pk).status == Account.Status.ACTIVE

    def test_una_solicitud_revisada_no_se_revisa_dos_veces(
        self, soporte, supervisor, cliente, cuenta
    ):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        solicitud = AdminRequest.objects.get()
        _revisar(supervisor, "rechazar", solicitud)
        resp = _revisar(supervisor, "aprobar", solicitud)
        assert "ya fue revisada" in resp.content.decode()
        assert Account.objects.get(pk=cuenta.pk).status == Account.Status.ACTIVE

    def test_las_solicitudes_no_se_editan_ni_borran(self, soporte, supervisor, cliente, cuenta):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        solicitud = AdminRequest.objects.get()
        borrar = reverse("admin:backoffice_adminrequest_delete", args=[solicitud.pk])
        for client in (soporte, supervisor):
            assert client.post(borrar, {"post": "yes"}).status_code == 403
        cambio = reverse("admin:backoffice_adminrequest_change", args=[solicitud.pk])
        soporte.post(cambio, {"reason": "otro motivo"})
        solicitud.refresh_from_db()
        assert solicitud.reason == "Pedido del cliente"


@pytest.mark.django_db
class TestAcciones:
    def _aprobar(self, soporte, supervisor, accion, cliente, **objetivo):
        resp = _solicitar(soporte, accion, cliente, **objetivo)
        assert AdminRequest.objects.filter(action=accion).exists(), resp.content.decode()[:2000]
        _revisar(supervisor, "aprobar", AdminRequest.objects.get(action=accion))

    def test_desbloquear_acceso(self, soporte, supervisor, cliente):
        _bloquear(cliente)
        self._aprobar(soporte, supervisor, "unlock_access", cliente)
        cliente.refresh_from_db()
        assert not auth.is_locked(cliente)
        assert cliente.failed_login_attempts == 0

    def test_desactivar_impide_el_ingreso_y_reactivar_lo_devuelve(
        self, soporte, supervisor, cliente
    ):
        def ingresa():
            import pyotp

            from apps.accounts.services import crypto

            secreto = pyotp.random_base32()
            cliente.totp_secret_encrypted = crypto.encrypt_secret(secreto)
            cliente.save(update_fields=["totp_secret_encrypted"])
            resp = APIClient().post(
                reverse("accounts:login-password"),
                {
                    "identifier": cliente.email,
                    "password": "Clave-Segura-2026",
                    "totp": pyotp.TOTP(secreto).now(),
                },
                format="json",
            )
            return resp.status_code

        assert ingresa() == 200
        self._aprobar(soporte, supervisor, "deactivate_client", cliente)
        cliente.refresh_from_db()
        assert cliente.is_active is False
        assert ingresa() == 401

        self._aprobar(soporte, supervisor, "reactivate_client", cliente)
        cliente.refresh_from_db()
        assert cliente.is_active is True
        assert ingresa() == 200

    def test_congelar_y_reactivar_cuenta(self, soporte, supervisor, cliente, cuenta):
        self._aprobar(soporte, supervisor, "freeze_account", cliente, cuenta=cuenta)
        assert Account.objects.get(pk=cuenta.pk).status == Account.Status.FROZEN
        self._aprobar(soporte, supervisor, "unfreeze_account", cliente, cuenta=cuenta)
        assert Account.objects.get(pk=cuenta.pk).status == Account.Status.ACTIVE

    def test_bloquear_tarjeta(self, soporte, supervisor, cliente, tarjeta):
        self._aprobar(soporte, supervisor, "block_card", cliente, tarjeta=tarjeta)
        assert Card.objects.get(pk=tarjeta.pk).status == Card.Status.BLOCKED


@pytest.mark.django_db
class TestValidaciones:
    def _error(self, resp):
        assert resp.status_code == 200
        assert not AdminRequest.objects.exists()
        return resp.content.decode()

    def test_la_cuenta_debe_ser_del_cliente(self, soporte, cliente, cuenta):
        from apps.banking.services import open_account

        otro = type(cliente).objects.create_user(
            username="otro@example.com", email="otro@example.com", password="x-Clave-2026"
        )
        ajena = open_account(otro)
        html = self._error(_solicitar(soporte, "freeze_account", cliente, cuenta=ajena))
        assert "no pertenece a ese cliente" in html

    def test_la_accion_pide_su_objetivo(self, soporte, cliente):
        html = self._error(_solicitar(soporte, "block_card", cliente))
        assert "requiere elegir una tarjeta" in html

    def test_no_se_aplica_al_personal_interno(self, soporte, supervisor):
        html = self._error(_solicitar(soporte, "deactivate_client", supervisor.user))
        assert "solo se aplican a clientes" in html

    def test_no_duplica_una_pendiente(self, soporte, cliente, cuenta):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        resp = _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        assert "Ya hay una solicitud pendiente igual" in resp.content.decode()
        assert AdminRequest.objects.count() == 1

    def test_pide_motivo(self, soporte, cliente, cuenta):
        resp = _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta, motivo="")
        assert resp.status_code == 200
        assert not AdminRequest.objects.exists()

    def test_al_aprobar_se_revalida_el_estado(self, soporte, supervisor, cliente):
        _bloquear(cliente)
        _solicitar(soporte, "unlock_access", cliente)
        auth.reset_failures(cliente)  # El bloqueo venció o se resolvió por otra vía.
        resp = _revisar(supervisor, "aprobar", AdminRequest.objects.get())
        assert "no está bloqueado" in resp.content.decode()
        assert AdminRequest.objects.get().status == AdminRequest.Status.PENDING


@pytest.mark.django_db
class TestPistaDeAuditoria:
    """Dada una acción administrativa, queda en la pista de auditoría de forma inalterable."""

    def test_cada_paso_queda_registrado_con_quien_lo_hizo(
        self, soporte, supervisor, cliente, cuenta
    ):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        solicitud = AdminRequest.objects.get()
        _revisar(supervisor, "aprobar", solicitud)

        creada = AuditLog.objects.get(action="admin.request_created")
        assert creada.user == soporte.user
        assert creada.metadata == {"requested_action": "freeze_account", "client": cliente.pk}
        aprobada = AuditLog.objects.get(action="admin.request_approved")
        assert aprobada.user == supervisor.user
        assert aprobada.entity_id == str(solicitud.pk)
        ejecutada = AuditLog.objects.get(action="account.freeze")
        assert ejecutada.user == supervisor.user
        assert ejecutada.entity == "cuenta" and ejecutada.entity_id == str(cuenta.pk)
        assert ejecutada.metadata == {
            "admin_request": solicitud.pk,
            "requested_by": soporte.user.pk,
            "approved_by": supervisor.user.pk,
        }

    def test_el_rechazo_tambien_queda(self, soporte, supervisor, cliente, cuenta):
        _solicitar(soporte, "freeze_account", cliente, cuenta=cuenta)
        _revisar(supervisor, "rechazar", AdminRequest.objects.get())
        assert AuditLog.objects.get(action="admin.request_rejected").user == supervisor.user

    def test_los_cambios_hechos_en_el_panel_tambien_quedan(self, superusuario, cliente):
        url = reverse("admin:accounts_user_change", args=[cliente.pk])
        form = superusuario.get(url).context["adminform"].form
        datos = {k: v for k, v in form.initial.items() if v is not None and k != "password"}
        datos.update(
            {
                "first_name": "Carla María",
                "date_joined_0": cliente.date_joined.strftime("%Y-%m-%d"),
                "date_joined_1": cliente.date_joined.strftime("%H:%M:%S"),
            }
        )
        datos.pop("date_joined", None)
        datos.pop("groups", None)
        datos.pop("user_permissions", None)
        datos.pop("last_login", None)
        resp = superusuario.post(url, datos)
        assert resp.status_code == 302, resp.context["adminform"].form.errors
        log = AuditLog.objects.get(action="admin.change")
        assert log.user == superusuario.user
        assert log.entity == "user" and log.entity_id == str(cliente.pk)
        assert "first_name" in log.metadata["change"] or "Nombres" in log.metadata["change"]
