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


class SecurityAlert(models.Model):
    """
    Alerta de seguridad para el monitoreo (HU20). Nace de las reglas de
    `apps.backoffice.alerts` sobre los intentos de inicio de sesión; los
    intentos repetidos suman ocurrencias a la alerta abierta en vez de crear otra.
    """

    class Kind(models.TextChoices):
        SPOOFING_LIVENESS = "spoofing_liveness", "posible suplantación: falló la prueba de vida"
        SPOOFING_FACE = "spoofing_face", "posible suplantación: rostro no coincide"
        ACCOUNT_LOCKED = "account_locked", "cuenta bloqueada por intentos fallidos"
        BRUTE_FORCE = "brute_force", "muchos intentos fallidos desde una IP"

    class Severity(models.TextChoices):
        HIGH = "high", "alta"
        MEDIUM = "medium", "media"

    class Status(models.TextChoices):
        OPEN = "open", "abierta"
        ATTENDED = "attended", "atendida"

    kind = models.CharField("tipo", max_length=32, choices=Kind.choices, db_column="tipo")
    severity = models.CharField(
        "severidad", max_length=8, choices=Severity.choices, db_column="severidad"
    )
    status = models.CharField(
        "estado", max_length=12, choices=Status.choices, default=Status.OPEN, db_column="estado"
    )
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="security_alerts",
        verbose_name="cliente",
        db_column="usuario_id",
    )
    identifier = models.CharField(
        "identificador", max_length=254, blank=True, default="", db_column="identificador"
    )
    ip_address = models.GenericIPAddressField("IP", null=True, blank=True, db_column="direccion_ip")
    description = models.CharField("detalle", max_length=300, db_column="detalle")
    occurrences = models.PositiveIntegerField("ocurrencias", default=1, db_column="ocurrencias")
    first_seen_at = models.DateTimeField(
        "primera vez", default=timezone.now, db_column="fecha_primera"
    )
    last_seen_at = models.DateTimeField(
        "última vez", default=timezone.now, db_column="fecha_ultima"
    )
    last_attempt = models.ForeignKey(
        "accounts.LoginAttempt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alerts",
        verbose_name="último intento",
        db_column="intento_login_id",
    )
    handled_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="security_alerts_handled",
        verbose_name="atendida por",
        db_column="atendida_por_id",
    )
    handled_at = models.DateTimeField(
        "fecha de atención", null=True, blank=True, db_column="fecha_atencion"
    )

    class Meta:
        db_table = "alerta_seguridad"
        verbose_name = "alerta de seguridad"
        verbose_name_plural = "alertas de seguridad"
        permissions = [
            ("attend_securityalert", "Puede marcar alertas como atendidas"),
            ("export_securityalert", "Puede exportar el reporte de alertas"),
        ]
        indexes = [
            models.Index(fields=["status", "last_seen_at"]),
            models.Index(fields=["kind", "status"]),
        ]

    def __str__(self) -> str:
        return f"#{self.pk} {self.get_kind_display()} [{self.get_severity_display()}]"
