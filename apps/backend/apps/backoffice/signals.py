"""Señales del panel: copia a la bitácora (HU19) y reglas de alertas (HU20)."""

from __future__ import annotations

from django.contrib.admin.models import ADDITION, CHANGE, DELETION

from apps.accounts.models import AuditLog

_ACTIONS = {ADDITION: "admin.add", CHANGE: "admin.change", DELETION: "admin.delete"}


def mirror_admin_log(sender, instance, created, **kwargs) -> None:
    if not created:
        return
    model = instance.content_type.model if instance.content_type_id else ""
    AuditLog.objects.create(
        user_id=instance.user_id,
        action=_ACTIONS.get(instance.action_flag, "admin.other"),
        entity=model[:64],
        entity_id=str(instance.object_id or "")[:64],
        metadata={
            "object": instance.object_repr[:200],
            "change": instance.get_change_message()[:500],
        },
    )


def evaluate_login_attempt(sender, instance, created, **kwargs) -> None:
    if not created:
        return
    from . import alerts

    alerts.evaluate(instance)
