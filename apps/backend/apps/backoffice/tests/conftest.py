"""Fixtures del panel: un cliente con cuenta y tarjeta, y una persona por rol."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client

from apps.backoffice import roles
from apps.banking.services import open_account
from apps.cards.services import issue_virtual_card

User = get_user_model()


@pytest.fixture(autouse=True)
def _estaticos_sin_manifiesto(settings):
    """Las pruebas no corren collectstatic y el admin pide sus estáticos."""
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def cliente(db):
    user = User.objects.create_user(
        username="cliente@example.com",
        email="cliente@example.com",
        password="Clave-Segura-2026",
        first_name="Carla",
        dni="41234567",
        is_identity_verified=True,
    )
    return user


@pytest.fixture
def cuenta(cliente):
    account = open_account(cliente)
    account.balance = Decimal("500.00")
    account.save(update_fields=["balance"])
    return account


@pytest.fixture
def tarjeta(cliente, cuenta):
    return issue_virtual_card(cliente, account_number=cuenta.number)


def _persona(correo, rol=None, **extra):
    user = User.objects.create_user(
        username=correo, email=correo, password="Clave-Interna-2026", is_staff=True, **extra
    )
    if rol:
        user.groups.add(Group.objects.get(name=rol))
    return user


def _sesion(user):
    client = Client()
    client.force_login(user)
    client.user = user
    return client


@pytest.fixture
def soporte(db):
    return _sesion(_persona("soporte@lumabank.test", roles.SUPPORT))


@pytest.fixture
def otro_soporte(db):
    return _sesion(_persona("soporte2@lumabank.test", roles.SUPPORT))


@pytest.fixture
def supervisor(db):
    return _sesion(_persona("supervisor@lumabank.test", roles.SUPERVISOR))


@pytest.fixture
def auditor(db):
    return _sesion(_persona("auditor@lumabank.test", roles.AUDITOR))


@pytest.fixture
def superusuario(db):
    return _sesion(_persona("admin@lumabank.test", is_superuser=True))
