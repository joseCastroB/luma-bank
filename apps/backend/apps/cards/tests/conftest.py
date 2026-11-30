"""Fixtures de la tarjeta: reutiliza los clientes y cuentas de la API bancaria."""

import pytest

from apps.banking.tests.conftest import (  # noqa: F401 (fixtures de pytest)
    _sin_red,
    api,
    cliente,
    con_saldo,
    cuenta_ajena,
    cuenta_pen,
    cuenta_usd,
    otro_cliente,
)
from apps.cards import services


@pytest.fixture
def tarjeta(cliente, cuenta_pen):  # noqa: F811
    return services.issue_virtual_card(cliente, account_number=cuenta_pen.number)


@pytest.fixture
def tarjeta_ajena(otro_cliente, cuenta_ajena):  # noqa: F811
    return services.issue_virtual_card(otro_cliente, account_number=cuenta_ajena.number)
