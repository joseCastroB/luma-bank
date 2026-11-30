"""Panel administrativo interno de Luma Bank (HU19)."""

from __future__ import annotations

from django import forms
from django.contrib import admin, messages

from . import services
from .models import AdminRequest

admin.site.site_header = "Luma Bank · Panel administrativo"
admin.site.site_title = "Luma Bank · Panel"
admin.site.index_title = "Funciones disponibles para tu rol"


class AdminRequestForm(forms.ModelForm):
    class Meta:
        model = AdminRequest
        fields = ("action", "client", "account", "card", "reason")
        widgets = {"reason": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        try:
            services.check_new(
                data["action"], data["client"], data.get("account"), data.get("card")
            )
        except services.AdminRequestError as exc:
            raise forms.ValidationError(str(exc)) from exc
        return data


@admin.register(AdminRequest)
class AdminRequestAdmin(admin.ModelAdmin):
    """
    Las solicitudes se crean y luego solo se revisan: nadie las edita ni borra.
    Quien tiene `add` las propone; quien tiene `approve` las aprueba o rechaza.
    """

    form = AdminRequestForm
    list_display = (
        "id",
        "action",
        "client",
        "status",
        "requested_by",
        "requested_at",
        "reviewed_by",
        "reviewed_at",
    )
    list_filter = ("status", "action")
    search_fields = ("client__email", "client__dni", "reason")
    autocomplete_fields = ("client", "account", "card")
    readonly_fields = (
        "action",
        "client",
        "account",
        "card",
        "reason",
        "status",
        "requested_by",
        "requested_at",
        "reviewed_by",
        "reviewed_at",
        "result",
    )
    actions = ["aprobar", "rechazar"]

    def get_readonly_fields(self, request, obj=None):
        # Al crear se llenan los campos del formulario; después todo es de solo lectura.
        return () if obj is None else self.readonly_fields

    def get_fields(self, request, obj=None):
        if obj is None:
            return AdminRequestForm.Meta.fields
        return self.readonly_fields

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_approve_permission(self, request):
        return request.user.has_perm(services.APPROVE_PERMISSION)

    def save_model(self, request, obj, form, change):
        created = services.create_request(
            request,
            action=obj.action,
            client=obj.client,
            account=obj.account,
            card=obj.card,
            reason=obj.reason,
        )
        obj.pk = created.pk
        obj._state.adding = False

    def _review(self, request, queryset, operation, verb):
        done = 0
        for admin_request in queryset.order_by("pk"):
            try:
                operation(request, admin_request)
                done += 1
            except services.AdminRequestError as exc:
                self.message_user(request, str(exc), messages.ERROR)
        if done:
            self.message_user(request, f"Solicitudes {verb}: {done}.", messages.SUCCESS)

    @admin.action(
        description="Aprobar y ejecutar las solicitudes seleccionadas", permissions=["approve"]
    )
    def aprobar(self, request, queryset):
        self._review(request, queryset, services.approve, "aprobadas")

    @admin.action(description="Rechazar las solicitudes seleccionadas", permissions=["approve"])
    def rechazar(self, request, queryset):
        self._review(request, queryset, services.reject, "rechazadas")
