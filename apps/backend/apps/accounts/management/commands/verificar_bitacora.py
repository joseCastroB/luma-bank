"""Comprueba que la cadena de hashes de la bitácora de auditoría esté intacta (HU19)."""

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.audit_chain import verify
from apps.accounts.models import AuditLog


class Command(BaseCommand):
    help = "Verifica que ningún registro de la bitácora de auditoría haya sido alterado."

    def handle(self, *args, **options):
        entries = AuditLog.objects.order_by("pk").iterator()
        broken = verify(entries)
        total = AuditLog.objects.count()
        if broken is not None:
            raise CommandError(
                f"La bitácora fue alterada: la cadena se rompe en el registro {broken} "
                f"(de {total})."
            )
        self.stdout.write(self.style.SUCCESS(f"Bitácora íntegra: {total} registros verificados."))
