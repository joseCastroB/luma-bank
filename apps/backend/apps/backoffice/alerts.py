"""
Reglas de alertas de seguridad (HU20).

Se evalúan con cada intento de inicio de sesión registrado:
- Prueba de vida fallida → posible suplantación (alta).
- Rostro que no coincide N veces en la ventana para la misma cuenta → posible
  suplantación (alta).
- Cuenta bloqueada por intentos fallidos (media).
- Muchos fallos desde una misma IP, o contra varias cuentas → fuerza bruta (alta).

Si ya hay una alerta abierta del mismo tipo y objetivo dentro de la ventana, se
suma una ocurrencia en vez de crear otra. Una alerta nueva de severidad alta se
avisa por correo a los oficiales de seguridad.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from smtplib import SMTPException

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.models import LoginAttempt

from .models import SecurityAlert

logger = logging.getLogger("luma.security")
Outcome = LoginAttempt.Outcome
Kind = SecurityAlert.Kind
Severity = SecurityAlert.Severity

FAILURES = [
    Outcome.BAD_FACE,
    Outcome.BAD_LIVENESS,
    Outcome.BAD_PASSWORD,
    Outcome.BAD_TOTP,
    Outcome.UNKNOWN_USER,
]


def _window() -> timedelta:
    return timedelta(minutes=settings.SECURITY_ALERT_WINDOW_MINUTES)


def evaluate(attempt: LoginAttempt) -> list[SecurityAlert]:
    """Aplica las reglas a un intento y devuelve las alertas creadas o actualizadas."""
    raised = []
    who = attempt.user.email if attempt.user_id else attempt.identifier

    if attempt.outcome == Outcome.BAD_LIVENESS:
        raised.append(
            _raise(
                attempt,
                Kind.SPOOFING_LIVENESS,
                Severity.HIGH,
                f"La prueba de vida falló al ingresar como {who}: podría ser una foto, "
                "un video o una máscara.",
            )
        )

    if attempt.outcome == Outcome.BAD_FACE and attempt.user_id:
        mismatches = LoginAttempt.objects.filter(
            user_id=attempt.user_id,
            outcome=Outcome.BAD_FACE,
            created_at__gte=attempt.created_at - _window(),
        ).count()
        if mismatches >= settings.SECURITY_FACE_MISMATCH_THRESHOLD:
            raised.append(
                _raise(
                    attempt,
                    Kind.SPOOFING_FACE,
                    Severity.HIGH,
                    f"{mismatches} rostros que no coinciden con {who} en "
                    f"{settings.SECURITY_ALERT_WINDOW_MINUTES} minutos.",
                )
            )

    if attempt.outcome == Outcome.LOCKED and attempt.user_id:
        raised.append(
            _raise(
                attempt,
                Kind.ACCOUNT_LOCKED,
                Severity.MEDIUM,
                f"La cuenta de {who} quedó bloqueada por intentos fallidos.",
            )
        )

    if attempt.outcome in FAILURES and attempt.ip_address:
        recent = LoginAttempt.objects.filter(
            ip_address=attempt.ip_address,
            outcome__in=FAILURES,
            created_at__gte=attempt.created_at - _window(),
        )
        failures = recent.count()
        targets = recent.values("identifier").distinct().count()
        if (
            failures >= settings.SECURITY_IP_FAILURE_THRESHOLD
            or targets >= settings.SECURITY_IP_TARGETS_THRESHOLD
        ):
            raised.append(
                _raise(
                    attempt,
                    Kind.BRUTE_FORCE,
                    Severity.HIGH,
                    f"{failures} intentos fallidos contra {targets} cuenta(s) desde la IP "
                    f"{attempt.ip_address}.",
                    by_ip=True,
                )
            )
    return raised


def _raise(
    attempt: LoginAttempt, kind: str, severity: str, description: str, *, by_ip: bool = False
) -> SecurityAlert:
    with transaction.atomic():
        open_alerts = SecurityAlert.objects.select_for_update().filter(
            kind=kind,
            status=SecurityAlert.Status.OPEN,
            last_seen_at__gte=attempt.created_at - _window(),
        )
        if by_ip:
            open_alerts = open_alerts.filter(ip_address=attempt.ip_address)
        elif attempt.user_id:
            open_alerts = open_alerts.filter(user_id=attempt.user_id)
        else:
            open_alerts = open_alerts.filter(identifier=attempt.identifier)

        alert = open_alerts.order_by("-last_seen_at").first()
        if alert is not None:
            SecurityAlert.objects.filter(pk=alert.pk).update(
                occurrences=F("occurrences") + 1,
                last_seen_at=attempt.created_at,
                last_attempt=attempt,
                description=description[:300],
            )
            alert.refresh_from_db()
            return alert

        alert = SecurityAlert.objects.create(
            kind=kind,
            severity=severity,
            user_id=None if by_ip else attempt.user_id,
            identifier="" if by_ip else attempt.identifier[:254],
            ip_address=attempt.ip_address,
            description=description[:300],
            first_seen_at=attempt.created_at,
            last_seen_at=attempt.created_at,
            last_attempt=attempt,
        )
        if severity == Severity.HIGH:
            transaction.on_commit(lambda: notify_officers(alert.pk), robust=True)
        return alert


def officers():
    from .roles import SECURITY_OFFICER

    return (
        get_user_model()
        .objects.filter(is_active=True, is_staff=True, groups__name=SECURITY_OFFICER)
        .exclude(email="")
    )


def notify_officers(alert_pk: int) -> int:
    """Avisa por correo a los oficiales de seguridad. Un fallo de correo no rompe nada."""
    if not settings.SECURITY_ALERT_EMAILS_ENABLED:
        return 0
    alert = SecurityAlert.objects.get(pk=alert_pk)
    recipients = list(officers().values_list("email", flat=True))
    if not recipients:
        return 0
    when = timezone.localtime(alert.first_seen_at)
    try:
        send_mail(
            f"Luma Bank · Alerta {alert.get_severity_display()}: {alert.get_kind_display()}",
            f"{alert.description}\n\n"
            f"Fecha: {when:%d/%m/%Y a las %H:%M}\n"
            f"IP: {alert.ip_address or '-'}\n\n"
            "Revísala en el panel administrativo, en Alertas de seguridad.",
            settings.DEFAULT_FROM_EMAIL,
            recipients,
        )
    except (SMTPException, OSError):
        logger.exception("No se pudo avisar la alerta de seguridad %s", alert.pk)
        return 0
    return len(recipients)
