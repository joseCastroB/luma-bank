"""Libro de Reclamaciones virtual: registro, constancia por correo y respuesta."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import Complaint

logger = logging.getLogger("luma.complaints")


def add_business_days(start: date, days: int) -> date:
    """Suma días hábiles (lunes a viernes). Los feriados no se descuentan."""
    current = start
    while days > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days -= 1
    return current


def register(data: dict, *, ip_address: str | None = None) -> Complaint:
    with transaction.atomic():
        complaint = Complaint.objects.create(
            **data,
            ip_address=ip_address,
            due_date=add_business_days(
                timezone.localdate(), settings.COMPLAINT_RESPONSE_BUSINESS_DAYS
            ),
        )
        # El código sale del id: correlativo, sin huecos visibles al usuario.
        complaint.code = f"LR-{complaint.created_at:%Y}-{complaint.pk:06d}"
        complaint.save(update_fields=["code"])
        transaction.on_commit(lambda: _send_receipt(complaint.pk), robust=True)
    return complaint


def _send(complaint: Complaint, subject: str, body: str) -> None:
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [complaint.email])
    except (SMTPException, OSError):
        logger.exception("No se pudo enviar el correo del reclamo %s", complaint.code)


def _send_receipt(complaint_pk: int) -> None:
    complaint = Complaint.objects.get(pk=complaint_pk)
    _send(
        complaint,
        f"Luma Bank: registramos tu {complaint.get_type_display()} {complaint.code}",
        f"Hola, {complaint.full_name}.\n\n"
        f"Registramos tu {complaint.get_type_display()} con el código {complaint.code} "
        f"el {timezone.localtime(complaint.created_at):%d/%m/%Y a las %H:%M}.\n\n"
        f"Producto o servicio: {complaint.get_product_display()}\n"
        f"Detalle: {complaint.detail}\n"
        f"Pedido: {complaint.request}\n\n"
        f"Te responderemos a este correo a más tardar el {complaint.due_date:%d/%m/%Y}.",
    )


def respond(complaint: Complaint, *, response: str, user) -> Complaint:
    complaint.response = response.strip()
    complaint.status = Complaint.Status.ANSWERED
    complaint.responded_by = user
    complaint.responded_at = timezone.now()
    complaint.save(update_fields=["response", "status", "responded_by", "responded_at"])
    transaction.on_commit(
        lambda: _send(
            complaint,
            f"Luma Bank: respuesta a tu {complaint.get_type_display()} {complaint.code}",
            f"Hola, {complaint.full_name}.\n\n{complaint.response}\n\n"
            f"Código de tu {complaint.get_type_display()}: {complaint.code}",
        ),
        robust=True,
    )
    return complaint
