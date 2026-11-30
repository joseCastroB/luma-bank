"""Solicitudes administrativas con aprobación de una segunda persona (HU19)."""

from __future__ import annotations

from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class AdminRequest(models.Model):
    """
    Acción sensible sobre un cliente. Quien la pide no puede aprobarla
    (principio de cuatro ojos): solo se ejecuta cuando otra persona con el
    permiso `approve_adminrequest` la aprueba.
    """

    class Action(models.TextChoices):
        UNLOCK_ACCESS = "unlock_access", "desbloquear acceso del cliente"
        DEACTIVATE_CLIENT = "deactivate_client", "desactivar cliente"
        REACTIVATE_CLIENT = "reactivate_client", "reactivar cliente"
        FREEZE_ACCOUNT = "freeze_account", "congelar cuenta bancaria"
        UNFREEZE_ACCOUNT = "unfreeze_account", "reactivar cuenta bancaria"
        BLOCK_CARD = "block_card", "bloquear tarjeta"

    class Status(models.TextChoices):
        PENDING = "pending", "pendiente"
        APPROVED = "approved", "aprobada y ejecutada"
        REJECTED = "rejected", "rechazada"

    action = models.CharField("acción", max_length=32, choices=Action.choices, db_column="accion")
    client = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="admin_requests",
        verbose_name="cliente",
        db_column="cliente_id",
    )
    account = models.ForeignKey(
        "banking.Account",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="admin_requests",
        verbose_name="cuenta",
        db_column="cuenta_id",
    )
    card = models.ForeignKey(
        "cards.Card",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="admin_requests",
        verbose_name="tarjeta",
        db_column="tarjeta_id",
    )
    reason = models.CharField("motivo", max_length=300, db_column="motivo")
    status = models.CharField(
        "estado",
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_column="estado",
    )
    requested_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="admin_requests_made",
        verbose_name="solicitada por",
        db_column="solicitante_id",
    )
    requested_at = models.DateTimeField(
        "fecha de solicitud", default=timezone.now, db_column="fecha_solicitud"
    )
    reviewed_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="admin_requests_reviewed",
        verbose_name="revisada por",
        db_column="revisor_id",
    )
    reviewed_at = models.DateTimeField(
        "fecha de revisión", null=True, blank=True, db_column="fecha_revision"
    )
    result = models.CharField(
        "resultado", max_length=300, blank=True, default="", db_column="resultado"
    )

    class Meta:
        db_table = "solicitud_administrativa"
        verbose_name = "solicitud administrativa"
        verbose_name_plural = "solicitudes administrativas"
        permissions = [("approve_adminrequest", "Puede aprobar o rechazar solicitudes")]
        indexes = [models.Index(fields=["status", "requested_at"])]
        constraints = [
            # Cuatro ojos también en la base: nadie revisa su propia solicitud.
            models.CheckConstraint(
                condition=~Q(reviewed_by=F("requested_by")),
                name="solicitud_revisor_distinto_del_solicitante",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"#{self.pk} {self.get_action_display()} · {self.client} [{self.get_status_display()}]"
        )
