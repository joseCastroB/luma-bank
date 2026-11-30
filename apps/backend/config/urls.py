"""URL raiz de Luma Bank."""

from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.views import TokenRefreshView

from config.health import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    # Endpoints por dominio (se iran completando en cada sprint).
    path("api/v1/accounts/", include("apps.accounts.urls")),
    path("api/v1/banking/", include("apps.banking.urls")),
    path("api/v1/cards/", include("apps.cards.urls")),
    path("api/v1/loans/", include("apps.loans.urls")),
    # Sitio institucional: tasas y Libro de Reclamaciones, sin sesión.
    path("api/v1/public/", include("apps.backoffice.public_urls")),
    # Los JWT solo se emiten en accounts/login/ (rostro o contrasena + TOTP).
    path("api/v1/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
]
