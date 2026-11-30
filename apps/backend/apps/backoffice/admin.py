"""Panel administrativo interno de Luma Bank (HU19) y monitoreo de alertas (HU20)."""

from __future__ import annotations

import csv
from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import format_html

from apps.accounts.services import audit

from . import complaints, services
from .models import AdminRequest, Complaint, SecurityAlert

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


_SEVERITY_COLOR = {SecurityAlert.Severity.HIGH: "#b42318", SecurityAlert.Severity.MEDIUM: "#b54708"}

EXPORT_COLUMNS = [
    ("ID", lambda a: a.pk),
    ("Primera vez", lambda a: f"{timezone.localtime(a.first_seen_at):%d/%m/%Y %H:%M:%S}"),
    ("Última vez", lambda a: f"{timezone.localtime(a.last_seen_at):%d/%m/%Y %H:%M:%S}"),
    ("Tipo", lambda a: a.get_kind_display()),
    ("Severidad", lambda a: a.get_severity_display()),
    ("Estado", lambda a: a.get_status_display()),
    ("Cliente", lambda a: a.user.email if a.user_id else ""),
    ("Identificador", lambda a: a.identifier),
    ("IP", lambda a: a.ip_address or ""),
    ("Ocurrencias", lambda a: a.occurrences),
    ("Detalle", lambda a: a.description),
    ("Atendida por", lambda a: a.handled_by.email if a.handled_by_id else ""),
    (
        "Fecha de atención",
        lambda a: f"{timezone.localtime(a.handled_at):%d/%m/%Y %H:%M:%S}" if a.handled_at else "",
    ),
]


@admin.register(SecurityAlert)
class SecurityAlertAdmin(admin.ModelAdmin):
    """
    Monitoreo de alertas: las genera el sistema, nadie las crea ni borra a mano.
    Quien tiene `attend` las marca como atendidas; quien tiene `export` descarga
    el reporte. Ambas acciones quedan en la bitácora.
    """

    change_list_template = "admin/backoffice/securityalert/change_list.html"
    list_display = (
        "id",
        "severidad",
        "kind",
        "status",
        "user",
        "ip_address",
        "occurrences",
        "last_seen_at",
        "handled_by",
    )
    list_display_links = ("id", "kind")
    list_filter = ("status", "severity", "kind", "last_seen_at")
    search_fields = ("identifier", "user__email", "user__dni", "ip_address", "description")
    date_hierarchy = "last_seen_at"
    ordering = ("-last_seen_at",)
    list_select_related = ("user", "handled_by")
    actions = ["marcar_atendidas", "exportar_csv"]

    @admin.display(description="severidad", ordering="severity")
    def severidad(self, alert):
        return format_html(
            '<strong style="color:{}">{}</strong>',
            _SEVERITY_COLOR.get(alert.severity, "inherit"),
            alert.get_severity_display().upper(),
        )

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in SecurityAlert._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_attend_permission(self, request):
        return request.user.has_perm("backoffice.attend_securityalert")

    def has_export_permission(self, request):
        return request.user.has_perm("backoffice.export_securityalert")

    def changelist_view(self, request, extra_context=None):
        since = timezone.now() - timedelta(hours=24)
        summary = SecurityAlert.objects.aggregate(
            open_high=Count(
                "pk",
                filter=Q(status=SecurityAlert.Status.OPEN, severity=SecurityAlert.Severity.HIGH),
            ),
            open_medium=Count(
                "pk",
                filter=Q(status=SecurityAlert.Status.OPEN, severity=SecurityAlert.Severity.MEDIUM),
            ),
            last_24h=Count("pk", filter=Q(last_seen_at__gte=since)),
            spoofing_open=Count(
                "pk",
                filter=Q(
                    status=SecurityAlert.Status.OPEN,
                    kind__in=[
                        SecurityAlert.Kind.SPOOFING_LIVENESS,
                        SecurityAlert.Kind.SPOOFING_FACE,
                    ],
                ),
            ),
        )
        extra_context = {**(extra_context or {}), "alert_summary": summary}
        return super().changelist_view(request, extra_context=extra_context)

    @admin.action(description="Marcar como atendidas", permissions=["attend"])
    def marcar_atendidas(self, request, queryset):
        now = timezone.now()
        attended = 0
        for alert in queryset.filter(status=SecurityAlert.Status.OPEN).order_by("pk"):
            alert.status = SecurityAlert.Status.ATTENDED
            alert.handled_by = request.user
            alert.handled_at = now
            alert.save(update_fields=["status", "handled_by", "handled_at"])
            audit.record(
                request,
                "security.alert_attended",
                entity="alerta_seguridad",
                entity_id=str(alert.pk),
                kind=alert.kind,
            )
            attended += 1
        self.message_user(request, f"Alertas atendidas: {attended}.", messages.SUCCESS)

    @admin.action(description="Exportar reporte (CSV)", permissions=["export"])
    def exportar_csv(self, request, queryset):
        alerts = list(queryset.select_related("user", "handled_by").order_by("-last_seen_at"))
        stamp = timezone.localtime()
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="alertas-seguridad-{stamp:%Y%m%d-%H%M}.csv"'
        )
        # BOM: Excel abre el archivo con tildes y eñes correctas.
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow([title for title, _ in EXPORT_COLUMNS])
        for alert in alerts:
            writer.writerow([value(alert) for _, value in EXPORT_COLUMNS])
        audit.record(
            request,
            "security.alerts_exported",
            entity="alerta_seguridad",
            entity_id="",
            count=len(alerts),
            ids=[a.pk for a in alerts][:200],
        )
        return response


class ComplaintResponseForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ("response",)
        widgets = {"response": forms.Textarea(attrs={"rows": 6})}

    def clean_response(self):
        response = self.cleaned_data["response"].strip()
        if len(response) < 20:
            raise forms.ValidationError("Escribe una respuesta completa para el cliente.")
        return response


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    """
    Libro de Reclamaciones: lo llena el público en el sitio. Soporte responde
    una sola vez (la respuesta se envía por correo); nadie edita lo registrado.
    """

    form = ComplaintResponseForm
    list_display = ("code", "type", "full_name", "product", "status", "created_at", "due_date")
    list_filter = ("status", "type", "product")
    search_fields = ("code", "full_name", "document_number", "email")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    _registered = (
        "code",
        "type",
        "status",
        "created_at",
        "due_date",
        "full_name",
        "document_type",
        "document_number",
        "email",
        "phone",
        "address",
        "product",
        "amount",
        "detail",
        "request",
    )
    _answer = ("response", "responded_by", "responded_at")

    def get_fields(self, request, obj=None):
        return (*self._registered, *self._answer)

    def get_readonly_fields(self, request, obj=None):
        if (
            obj is not None
            and obj.status == Complaint.Status.RECEIVED
            and self.has_change_permission(request, obj)
        ):
            return (*self._registered, "responded_by", "responded_at")
        return (*self._registered, *self._answer)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        # Responder es el único cambio posible, y solo mientras no tenga respuesta.
        if not request.user.has_perm("backoffice.respond_complaint"):
            return False
        return obj is None or obj.status == Complaint.Status.RECEIVED

    def save_model(self, request, obj, form, change):
        complaints.respond(obj, response=form.cleaned_data["response"], user=request.user)
        audit.record(
            request,
            "complaint.responded",
            entity="libro_reclamaciones",
            entity_id=obj.code,
        )
