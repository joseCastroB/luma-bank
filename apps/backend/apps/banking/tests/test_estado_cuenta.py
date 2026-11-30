"""HU18: estado de cuenta en PDF con movimientos, saldo final y datos del cliente."""

import base64
import re
import zlib
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.banking.models import Account, Transaction
from apps.banking.services import settle
from apps.banking.statements import build_statement


def _texto_pdf(contenido: bytes) -> str:
    """Texto de los streams del PDF (reportlab los codifica en ASCII85 y los comprime)."""
    partes = []
    for stream in re.findall(rb"stream\r?\n(.*?)endstream", contenido, re.DOTALL):
        datos = stream.strip()
        if datos.endswith(b"~>"):
            datos = base64.a85decode(datos[:-2])
        try:
            partes.append(zlib.decompress(datos).decode("latin-1"))
        except zlib.error:
            partes.append(datos.decode("latin-1", errors="ignore"))
    return "\n".join(partes)


def _el_dia(tx: Transaction, dia: date, hora: int = 12) -> Transaction:
    momento = timezone.make_aware(datetime.combine(dia, time(hora)))
    Transaction.objects.filter(pk=tx.pk).update(created_at=momento, completed_at=momento)
    tx.refresh_from_db()
    return tx


def _deposito(cuenta, monto, dia):
    cuenta.refresh_from_db()
    return _el_dia(
        settle(kind=Transaction.Kind.DEPOSIT, amount=Decimal(monto), destination=cuenta), dia
    )


def _cargo(origen, destino, monto, dia, fee="0"):
    origen.refresh_from_db()
    destino.refresh_from_db()
    tx = settle(
        kind=Transaction.Kind.OWN_TRANSFER,
        amount=Decimal(monto),
        fee=Decimal(fee),
        source=origen,
        destination=destino,
        concept="Pago de alquiler",
    )
    return _el_dia(tx, dia)


def _pedir(api, cuenta, desde, hasta):
    return api.get(
        reverse("banking:account-statement", args=[cuenta.number]),
        {"date_from": desde, "date_to": hasta},
    )


HOY = date(2026, 11, 20)


@pytest.fixture
def movimientos(cliente, cuenta_pen, cuenta_pen_2):
    """Saldo actual 1000 + movimientos antes, durante y después de octubre."""
    antes = _deposito(cuenta_pen, "200.00", date(2026, 9, 15))
    dentro = [
        _deposito(cuenta_pen, "300.00", date(2026, 10, 1)),
        _cargo(cuenta_pen, cuenta_pen_2, "150.00", date(2026, 10, 10), fee="2.50"),
        _deposito(cuenta_pen, "50.00", date(2026, 10, 31)),
    ]
    despues = _deposito(cuenta_pen, "400.00", date(2026, 11, 2))
    return {"antes": antes, "dentro": dentro, "despues": despues}


@pytest.mark.django_db
class TestSaldos:
    def test_reconstruye_saldo_inicial_y_final_desde_el_saldo_actual(self, cuenta_pen, movimientos):
        cuenta_pen.refresh_from_db()
        assert cuenta_pen.balance == Decimal("1797.50")

        estado = build_statement(cuenta_pen, start=date(2026, 10, 1), end=date(2026, 10, 31))
        # Final = actual − depósito de noviembre; inicial = final − neto de octubre.
        assert estado.closing_balance == Decimal("1397.50")
        assert estado.opening_balance == Decimal("1200.00")
        assert estado.total_credits == Decimal("350.00")
        assert estado.total_debits == Decimal("152.50")
        assert [line.tx for line in estado.lines] == movimientos["dentro"]
        assert [line.balance for line in estado.lines] == [
            Decimal("1500.00"),
            Decimal("1347.50"),
            Decimal("1397.50"),
        ]
        cargo = estado.lines[1]
        assert cargo.debit == Decimal("152.50") and cargo.credit is None
        assert cargo.description.startswith("Pago de alquiler · ****")

    def test_desde_la_otra_cuenta_el_mismo_movimiento_es_abono(self, cuenta_pen_2, movimientos):
        estado = build_statement(cuenta_pen_2, start=date(2026, 10, 1), end=date(2026, 10, 31))
        [linea] = estado.lines
        assert linea.credit == Decimal("150.00") and linea.debit is None
        assert estado.opening_balance == Decimal("0.00")
        assert estado.closing_balance == Decimal("150.00")

    def test_la_conversion_abona_el_monto_convertido(self, cuenta_pen, cuenta_usd):
        tx = settle(
            kind=Transaction.Kind.CURRENCY_EXCHANGE,
            amount=Decimal("350.00"),
            source=cuenta_pen,
            destination=cuenta_usd,
            credited=Decimal("100.00"),
            rate=Decimal("3.5000"),
        )
        hoy = timezone.localdate(tx.created_at)
        estado = build_statement(cuenta_usd, start=hoy, end=hoy)
        assert estado.lines[0].credit == Decimal("100.00")
        assert estado.opening_balance == Decimal("100.00")
        assert estado.closing_balance == Decimal("200.00")

    def test_ignora_operaciones_pendientes_y_fallidas(self, cuenta_pen, movimientos):
        for estado_tx in (Transaction.Status.PENDING, Transaction.Status.FAILED):
            Transaction.objects.create(
                operation_code=f"LBPRUEBA{estado_tx[:4].upper()}000000",
                kind=Transaction.Kind.WITHDRAWAL,
                source_account=cuenta_pen,
                amount=Decimal("999.00"),
                status=estado_tx,
            )
        hoy = timezone.localdate()
        estado = build_statement(cuenta_pen, start=hoy, end=hoy)
        assert estado.lines == []
        assert estado.opening_balance == estado.closing_balance == Decimal("1797.50")

    def test_los_limites_del_periodo_son_inclusivos_en_hora_de_lima(self, cuenta_pen):
        tx = _deposito(cuenta_pen, "10.00", date(2026, 10, 31))
        momento = timezone.make_aware(datetime.combine(date(2026, 10, 31), time(23, 59, 30)))
        Transaction.objects.filter(pk=tx.pk).update(created_at=momento)
        assert (
            len(build_statement(cuenta_pen, start=date(2026, 10, 31), end=date(2026, 10, 31)).lines)
            == 1
        )
        assert (
            build_statement(cuenta_pen, start=date(2026, 11, 1), end=date(2026, 11, 1)).lines == []
        )


@pytest.mark.django_db
class TestPdf:
    @pytest.fixture(autouse=True)
    def _dni(self, cliente):
        cliente.dni = "45678912"
        cliente.save(update_fields=["dni"])

    def test_descarga_el_pdf_con_movimientos_saldo_final_y_datos_del_cliente(
        self, api, cliente, cuenta_pen, movimientos
    ):
        resp = _pedir(api, cuenta_pen, "2026-10-01", "2026-10-31")
        assert resp.status_code == 200
        assert resp["Content-Type"] == "application/pdf"
        assert resp["Content-Disposition"] == (
            f'attachment; filename="estado-cuenta-{cuenta_pen.number[-4:]}-20261001-20261031.pdf"'
        )
        assert resp.content.startswith(b"%PDF")

        texto = _texto_pdf(resp.content)
        # Datos del cliente y de la cuenta.
        assert "45678912" in texto
        assert cliente.email in texto
        assert cuenta_pen.number in texto
        assert "01/10/2026 al 31/10/2026" in texto
        # Movimientos del periodo, y solo esos.
        for tx in movimientos["dentro"]:
            assert tx.operation_code in texto
        assert movimientos["antes"].operation_code not in texto
        assert movimientos["despues"].operation_code not in texto
        # Saldos.
        assert "Saldo final" in texto
        assert "S/ 1,397.50" in texto
        assert "S/ 1,200.00" in texto

    def test_registra_la_descarga_en_la_bitacora(self, api, cliente, cuenta_pen):
        _pedir(api, cuenta_pen, "2026-10-01", "2026-10-31")
        log = AuditLog.objects.get(user=cliente, action="account.statement")
        assert log.metadata == {"date_from": "2026-10-01", "date_to": "2026-10-31"}

    def test_periodo_sin_movimientos(self, api, cuenta_pen):
        resp = _pedir(api, cuenta_pen, "2026-01-01", "2026-01-31")
        assert resp.status_code == 200
        texto = _texto_pdf(resp.content)
        assert "No hubo movimientos en este periodo." in texto
        assert "S/ 1,000.00" in texto

    def test_muchos_movimientos_ocupan_varias_paginas(self, api, cuenta_pen):
        dia = date(2026, 10, 5)
        for _ in range(70):
            _deposito(cuenta_pen, "1.00", dia)
        resp = _pedir(api, cuenta_pen, "2026-10-01", "2026-10-31")
        paginas = len(re.findall(rb"/Type /Page\b", resp.content))
        assert paginas >= 2
        assert f"gina {paginas}" in _texto_pdf(resp.content)

    def test_no_descarga_el_estado_de_una_cuenta_ajena(self, api, cuenta_ajena):
        resp = _pedir(api, cuenta_ajena, "2026-10-01", "2026-10-31")
        assert resp.status_code == 404

    @pytest.mark.parametrize(
        ("desde", "hasta", "mensaje"),
        [
            ("2026-10-31", "2026-10-01", "mayor que la final"),
            ("2025-01-01", "2026-01-02", "máximo un año"),
            ("2026-10-01", None, None),
            ("2026-10-99", "2026-10-31", None),
        ],
    )
    def test_valida_el_periodo(self, api, cuenta_pen, desde, hasta, mensaje):
        params = {"date_from": desde}
        if hasta:
            params["date_to"] = hasta
        resp = api.get(reverse("banking:account-statement", args=[cuenta_pen.number]), params)
        assert resp.status_code == 400
        if mensaje:
            assert mensaje in str(resp.json())

    def test_no_acepta_fechas_futuras(self, api, cuenta_pen):
        manana = timezone.localdate() + timedelta(days=1)
        resp = _pedir(api, cuenta_pen, timezone.localdate().isoformat(), manana.isoformat())
        assert resp.status_code == 400
        assert "futura" in str(resp.json())

    def test_requiere_sesion(self, cuenta_pen):
        from rest_framework.test import APIClient

        resp = _pedir(APIClient(), cuenta_pen, "2026-10-01", "2026-10-31")
        assert resp.status_code == 401


def test_el_saldo_no_cambia_al_generar(db, api, cuenta_pen):
    antes = Account.objects.get(pk=cuenta_pen.pk).balance
    _pedir(api, cuenta_pen, "2026-10-01", "2026-10-31")
    assert Account.objects.get(pk=cuenta_pen.pk).balance == antes


def test_el_spa_puede_leer_el_nombre_del_archivo(db, api, cuenta_pen):
    """Sin exponer la cabecera por CORS, el navegador descarta el nombre del PDF."""
    resp = api.get(
        reverse("banking:account-statement", args=[cuenta_pen.number]),
        {"date_from": "2026-10-01", "date_to": "2026-10-31"},
        HTTP_ORIGIN="http://localhost:5173",
    )
    assert "Content-Disposition" in resp["Access-Control-Expose-Headers"]
