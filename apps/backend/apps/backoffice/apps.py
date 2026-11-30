from django.apps import AppConfig
from django.db.models.signals import post_migrate, post_save


class BackofficeConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.backoffice"
    label = "backoffice"
    verbose_name = "Panel administrativo"

    def ready(self):
        from django.contrib.admin.models import LogEntry

        from apps.accounts.models import LoginAttempt

        from . import roles, signals

        # Tras cada migrate se sincronizan los roles con su lista de permisos.
        post_migrate.connect(roles.sync_roles_signal, sender=self)
        # Todo cambio hecho desde el panel queda también en la bitácora inalterable.
        post_save.connect(signals.mirror_admin_log, sender=LogEntry)
        # Cada intento de inicio de sesión pasa por las reglas de alertas (HU20).
        post_save.connect(signals.evaluate_login_attempt, sender=LoginAttempt)
