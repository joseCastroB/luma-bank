"""
Roles internos y sus permisos (segregación de funciones, HU19).

El panel de Django solo muestra a cada persona los módulos y acciones que sus
permisos permiten. Los roles se sincronizan después de cada `migrate`, así que
esta lista es la fuente de verdad: lo que no esté aquí se le quita al grupo.
"""

from __future__ import annotations

from django.contrib.auth.models import Group, Permission
from django.db import transaction

_CONSULTA = [
    "accounts.view_user",
    "accounts.view_loginattempt",
    "banking.view_account",
    "banking.view_transaction",
    "cards.view_card",
]

SUPPORT = "Operador de soporte"
SUPERVISOR = "Supervisor de operaciones"
AUDITOR = "Auditor"
SECURITY_OFFICER = "Oficial de seguridad"

ROLES: dict[str, list[str]] = {
    # Atiende al cliente y propone acciones; no puede ejecutarlas.
    SUPPORT: [
        *_CONSULTA,
        "backoffice.view_adminrequest",
        "backoffice.add_adminrequest",
        "backoffice.view_complaint",
        "backoffice.respond_complaint",
    ],
    # Revisa lo propuesto y aprueba o rechaza; no propone.
    SUPERVISOR: [
        *_CONSULTA,
        "backoffice.view_adminrequest",
        "backoffice.approve_adminrequest",
        "backoffice.view_complaint",
    ],
    # Solo lectura de la pista de auditoría y de las solicitudes.
    AUDITOR: [
        "accounts.view_user",
        "accounts.view_loginattempt",
        "accounts.view_auditlog",
        "backoffice.view_adminrequest",
        "backoffice.view_securityalert",
        "backoffice.view_complaint",
    ],
    # Monitorea intentos fallidos y alertas, las atiende y exporta el reporte (HU20).
    SECURITY_OFFICER: [
        "accounts.view_user",
        "accounts.view_loginattempt",
        "backoffice.view_securityalert",
        "backoffice.attend_securityalert",
        "backoffice.export_securityalert",
    ],
}


def _permission(label: str) -> Permission:
    """
    `app.accion_modelo` → el permiso de ese modelo exacto. Una base con historia
    conserva content types de modelos ya renombrados o borrados, que pueden
    repetir el codename dentro de la misma app; (app, modelo) sí es único.
    """
    app_label, codename = label.split(".")
    model = codename.split("_", 1)[1]
    return Permission.objects.get(
        content_type__app_label=app_label, content_type__model=model, codename=codename
    )


def sync_roles() -> None:
    # Todo o nada: un permiso que no se encuentre no deja roles a medias.
    with transaction.atomic():
        for name, permissions in ROLES.items():
            group, _ = Group.objects.get_or_create(name=name)
            group.permissions.set([_permission(label) for label in permissions])


def sync_roles_signal(sender, **kwargs) -> None:
    sync_roles()
