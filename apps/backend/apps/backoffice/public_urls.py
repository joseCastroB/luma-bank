"""Rutas públicas del sitio institucional (sin sesión)."""

from django.urls import path

from . import public_api

app_name = "public"

urlpatterns = [
    path("rates/", public_api.PublicRatesView.as_view(), name="rates"),
    path("complaints/", public_api.ComplaintView.as_view(), name="complaints"),
]
