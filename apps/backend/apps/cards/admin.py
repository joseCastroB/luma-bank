from django.contrib import admin

from .models import Card, CardTransaction


@admin.register(Card)
class CardAdmin(admin.ModelAdmin):
    list_display = ("__str__", "user", "account", "status", "daily_limit", "created_at")
    list_filter = ("kind", "status")
    search_fields = ("last4", "user__email", "user__dni", "account__number")
    readonly_fields = ("token", "last4", "created_at")


@admin.register(CardTransaction)
class CardTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "card",
        "merchant",
        "amount",
        "currency",
        "is_online",
        "status",
        "decline_reason",
        "created_at",
    )
    list_filter = ("status", "is_online", "decline_reason")
    search_fields = ("merchant", "authorization_code", "card__last4")
