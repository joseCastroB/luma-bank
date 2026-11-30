"""
Ciclo de una solicitud administrativa: proponer → aprobar (y ejecutar) o rechazar.

Reglas:
- La acción recae sobre un cliente, nunca sobre personal interno.
- Quien propone no aprueba ni rechaza (cuatro ojos), sea cual sea su rol.
- Al aprobar se vuelven a comprobar las condiciones: el estado pudo cambiar.
- Cada paso queda en la bitácora inalterable con quién lo hizo.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.accounts.services import audit, auth
from apps.banking.models import Account
from apps.cards.models import Card

from .models import AdminRequest

Action = AdminRequest.Action
APPROVE_PERMISSION = "backoffice.approve_adminrequest"

# Qué objeto exige cada acción además del cliente.
TARGET = {
    Action.UNLOCK_ACCESS: None,
    Action.DEACTIVATE_CLIENT: None,
    Action.REACTIVATE_CLIENT: None,
    Action.FREEZE_ACCOUNT: "account",
    Action.UNFREEZE_ACCOUNT: "account",
    Action.BLOCK_CARD: "card",
}
# Nombre con el que cada acción ejecutada queda en la bitácora.
AUDIT_ACTION = {
    Action.UNLOCK_ACCESS: "account.unlock",
    Action.DEACTIVATE_CLIENT: "client.deactivate",
    Action.REACTIVATE_CLIENT: "client.reactivate",
    Action.FREEZE_ACCOUNT: "account.freeze",
    Action.UNFREEZE_ACCOUNT: "account.unfreeze",
    Action.BLOCK_CARD: "card.block",
}


class AdminRequestError(Exception):
    pass


def check(action, client, account=None, card=None) -> None:
    """Valida que la acción tenga sentido sobre ese cliente y en su estado actual."""
    if client is None:
        raise AdminRequestError("Elige el cliente.")
    if client.is_staff or client.is_superuser:
        raise AdminRequestError("Las acciones del panel solo se aplican a clientes.")

    target = TARGET[action]
    if target == "account" and account is None:
        raise AdminRequestError("Esta acción requiere elegir una cuenta del cliente.")
    if target == "card" and card is None:
        raise AdminRequestError("Esta acción requiere elegir una tarjeta del cliente.")
    if target != "account" and account is not None:
        raise AdminRequestError("Esta acción no usa una cuenta: deja el campo vacío.")
    if target != "card" and card is not None:
        raise AdminRequestError("Esta acción no usa una tarjeta: deja el campo vacío.")
    if account is not None and account.user_id != client.pk:
        raise AdminRequestError("La cuenta no pertenece a ese cliente.")
    if card is not None and card.user_id != client.pk:
        raise AdminRequestError("La tarjeta no pertenece a ese cliente.")

    if action == Action.UNLOCK_ACCESS and not auth.is_locked(client):
        raise AdminRequestError("El acceso de ese cliente no está bloqueado.")
    if action == Action.DEACTIVATE_CLIENT and not client.is_active:
        raise AdminRequestError("El cliente ya está desactivado.")
    if action == Action.REACTIVATE_CLIENT and client.is_active:
        raise AdminRequestError("El cliente ya está activo.")
    if action == Action.FREEZE_ACCOUNT and account.status != Account.Status.ACTIVE:
        raise AdminRequestError("Solo se congela una cuenta activa.")
    if action == Action.UNFREEZE_ACCOUNT and account.status != Account.Status.FROZEN:
        raise AdminRequestError("La cuenta no está congelada.")
    if action == Action.BLOCK_CARD and card.status not in (Card.Status.ACTIVE, Card.Status.FROZEN):
        raise AdminRequestError("La tarjeta ya no está en uso.")


def check_new(action, client, account=None, card=None) -> None:
    """Lo de `check` y, además, que no haya otra solicitud pendiente igual."""
    check(action, client, account, card)
    duplicate = AdminRequest.objects.filter(
        status=AdminRequest.Status.PENDING,
        action=action,
        client=client,
        account=account,
        card=card,
    )
    if duplicate.exists():
        raise AdminRequestError("Ya hay una solicitud pendiente igual para ese cliente.")


def create_request(http_request, *, action, client, reason, account=None, card=None):
    reason = (reason or "").strip()
    if not reason:
        raise AdminRequestError("Explica el motivo de la solicitud.")
    check_new(action, client, account, card)

    admin_request = AdminRequest.objects.create(
        action=action,
        client=client,
        account=account,
        card=card,
        reason=reason[:300],
        requested_by=http_request.user,
    )
    audit.record(
        http_request,
        "admin.request_created",
        entity="solicitud_administrativa",
        entity_id=str(admin_request.pk),
        requested_action=action,
        client=client.pk,
    )
    return admin_request


def _lock_pending(admin_request: AdminRequest, reviewer) -> AdminRequest:
    locked = (
        # Cuenta y tarjeta son nullables (LEFT JOIN): solo se bloquea la solicitud.
        AdminRequest.objects.select_for_update(of=("self",))
        .select_related("client", "account", "card")
        .get(pk=admin_request.pk)
    )
    if locked.status != AdminRequest.Status.PENDING:
        raise AdminRequestError(f"La solicitud #{locked.pk} ya fue revisada.")
    if locked.requested_by_id == reviewer.pk:
        raise AdminRequestError(
            f"No puedes revisar la solicitud #{locked.pk}: la pediste tú "
            "(principio de cuatro ojos)."
        )
    if not reviewer.has_perm(APPROVE_PERMISSION):
        raise AdminRequestError("Tu rol no puede aprobar ni rechazar solicitudes.")
    return locked


def _execute(admin_request: AdminRequest) -> str:
    client, account, card = admin_request.client, admin_request.account, admin_request.card
    action = admin_request.action
    if action == Action.UNLOCK_ACCESS:
        auth.reset_failures(client)
        return "Acceso desbloqueado e intentos fallidos reiniciados."
    if action in (Action.DEACTIVATE_CLIENT, Action.REACTIVATE_CLIENT):
        client.is_active = action == Action.REACTIVATE_CLIENT
        client.save(update_fields=["is_active"])
        return (
            "Cliente reactivado."
            if client.is_active
            else "Cliente desactivado: ya no puede ingresar."
        )
    if action in (Action.FREEZE_ACCOUNT, Action.UNFREEZE_ACCOUNT):
        account = Account.objects.select_for_update().get(pk=account.pk)
        frozen = action == Action.FREEZE_ACCOUNT
        account.status = Account.Status.FROZEN if frozen else Account.Status.ACTIVE
        account.save(update_fields=["status"])
        return f"Cuenta ****{account.number[-4:]} {'congelada' if frozen else 'reactivada'}."
    if action == Action.BLOCK_CARD:
        card = Card.objects.select_for_update().get(pk=card.pk)
        card.status = Card.Status.BLOCKED
        card.save(update_fields=["status"])
        return f"Tarjeta ****{card.last4} bloqueada por el banco."
    raise AdminRequestError("Acción desconocida.")


def approve(http_request, admin_request: AdminRequest) -> AdminRequest:
    reviewer = http_request.user
    with transaction.atomic():
        admin_request = _lock_pending(admin_request, reviewer)
        # El estado pudo cambiar desde que se pidió (p. ej. el bloqueo ya venció).
        check(admin_request.action, admin_request.client, admin_request.account, admin_request.card)
        result = _execute(admin_request)

        admin_request.status = AdminRequest.Status.APPROVED
        admin_request.reviewed_by = reviewer
        admin_request.reviewed_at = timezone.now()
        admin_request.result = result
        admin_request.save(update_fields=["status", "reviewed_by", "reviewed_at", "result"])

        audit.record(
            http_request,
            "admin.request_approved",
            entity="solicitud_administrativa",
            entity_id=str(admin_request.pk),
            requested_action=admin_request.action,
            requested_by=admin_request.requested_by_id,
        )
        target = admin_request.card or admin_request.account or admin_request.client
        audit.record(
            http_request,
            AUDIT_ACTION[admin_request.action],
            entity={Card: "tarjeta", Account: "cuenta"}.get(type(target), "usuario"),
            entity_id=str(target.pk),
            admin_request=admin_request.pk,
            requested_by=admin_request.requested_by_id,
            approved_by=reviewer.pk,
        )
    return admin_request


def reject(http_request, admin_request: AdminRequest) -> AdminRequest:
    reviewer = http_request.user
    with transaction.atomic():
        admin_request = _lock_pending(admin_request, reviewer)
        admin_request.status = AdminRequest.Status.REJECTED
        admin_request.reviewed_by = reviewer
        admin_request.reviewed_at = timezone.now()
        admin_request.result = "Rechazada: no se ejecutó ninguna acción."
        admin_request.save(update_fields=["status", "reviewed_by", "reviewed_at", "result"])
        audit.record(
            http_request,
            "admin.request_rejected",
            entity="solicitud_administrativa",
            entity_id=str(admin_request.pk),
            requested_action=admin_request.action,
            requested_by=admin_request.requested_by_id,
        )
    return admin_request
