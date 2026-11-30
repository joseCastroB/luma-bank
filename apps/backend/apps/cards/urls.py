"""Rutas de la tarjeta de débito virtual."""

from django.urls import path

from . import views

app_name = "cards"

urlpatterns = [
    path("", views.CardsView.as_view(), name="cards"),
    path("<int:card_id>/", views.CardDetailView.as_view(), name="card-detail"),
    path("<int:card_id>/freeze/", views.CardFreezeView.as_view(), name="card-freeze"),
    path(
        "<int:card_id>/online-purchases/",
        views.CardOnlinePurchasesView.as_view(),
        name="card-online-purchases",
    ),
    path("<int:card_id>/daily-limit/", views.CardDailyLimitView.as_view(), name="card-daily-limit"),
    path("<int:card_id>/purchases/", views.CardPurchasesView.as_view(), name="card-purchases"),
]
