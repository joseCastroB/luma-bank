from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AuditLog, DniValidationLog, FaceEmbedding, LoginAttempt, Notification, User


@admin.register(User)
class LumaUserAdmin(UserAdmin):
    list_display = (
        "email",
        "dni",
        "full_name",
        "is_identity_verified",
        "locked_until",
        "is_active",
    )
    search_fields = ("email", "dni", "first_name", "last_name")
    list_filter = ("is_identity_verified", "is_staff", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        (
            "Luma Bank",
            {
                "fields": (
                    "dni",
                    "birth_date",
                    "is_identity_verified",
                    "totp_secret_encrypted",
                    "failed_facial_attempts",
                    "failed_login_attempts",
                    "locked_until",
                )
            },
        ),
    )
    # El bloqueo solo se levanta con una solicitud aprobada por otra persona (HU19),
    # que deja registro de auditoría.
    readonly_fields = (
        "totp_secret_encrypted",
        "failed_facial_attempts",
        "failed_login_attempts",
        "locked_until",
    )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if request.user.is_superuser or obj is None:
            return fieldsets
        # Los roles internos ven datos personales y de seguridad, no credenciales ni permisos.
        return (
            (None, {"fields": ("username",)}),
            ("Datos personales", {"fields": ("first_name", "last_name", "email")}),
            (
                "Luma Bank",
                {
                    "fields": (
                        "dni",
                        "birth_date",
                        "is_identity_verified",
                        "is_active",
                        "failed_facial_attempts",
                        "failed_login_attempts",
                        "locked_until",
                    )
                },
            ),
            ("Fechas", {"fields": ("last_login", "date_joined")}),
        )


@admin.register(LoginAttempt)
class LoginAttemptAdmin(admin.ModelAdmin):
    list_display = ("identifier", "method", "outcome", "suspicious", "ip_address", "created_at")
    list_filter = ("method", "outcome", "suspicious")
    search_fields = ("identifier", "ip_address")
    readonly_fields = tuple(f.name for f in LoginAttempt._meta.fields)


@admin.register(FaceEmbedding)
class FaceEmbeddingAdmin(admin.ModelAdmin):
    list_display = ("user", "bucket", "object_key", "dimensions", "algorithm", "created_at")
    search_fields = ("user__email", "object_key")
    readonly_fields = ("created_at", "updated_at")


@admin.register(DniValidationLog)
class DniValidationLogAdmin(admin.ModelAdmin):
    list_display = ("dni", "mode", "result", "created_at")
    list_filter = ("mode", "result")
    search_fields = ("dni",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Solo lectura: la bitácora no se edita ni se borra."""

    list_display = ("created_at", "action", "user", "entity", "entity_id", "ip_address")
    list_filter = ("action", "entity")
    search_fields = ("action", "entity_id", "user__email")
    readonly_fields = (
        "created_at",
        "action",
        "user",
        "entity",
        "entity_id",
        "ip_address",
        "metadata",
        "previous_hash",
        "hash",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "kind", "created_at", "emailed_at", "read_at")
    list_filter = ("kind",)
    search_fields = ("title", "user__email", "transaction__operation_code")
    readonly_fields = ("created_at", "emailed_at")
