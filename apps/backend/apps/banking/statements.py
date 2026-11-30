"""
HU18: estado de cuenta en PDF para un periodo.

Los saldos se reconstruyen hacia atrás desde el saldo actual de la cuenta:
saldo final = saldo actual − movimientos posteriores al periodo, y
saldo inicial = saldo final − movimientos del periodo. Así el estado siempre
cuadra con la cuenta, aunque haya operaciones después de la fecha de corte.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO

from django.db.models import Q
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import Account, Transaction
from .receipts import mask

# Una operación pendiente o fallida no movió el saldo.
APPLIED = [Transaction.Status.COMPLETED, Transaction.Status.REVERSED]
MAX_DAYS = 366


@dataclass
class Line:
    tx: Transaction
    date: datetime
    description: str
    debit: Decimal | None
    credit: Decimal | None
    balance: Decimal


@dataclass
class Statement:
    account: Account
    start: date
    end: date
    opening_balance: Decimal
    closing_balance: Decimal
    lines: list[Line] = field(default_factory=list)

    @property
    def total_debits(self) -> Decimal:
        return sum((line.debit or 0 for line in self.lines), Decimal("0"))

    @property
    def total_credits(self) -> Decimal:
        return sum((line.credit or 0 for line in self.lines), Decimal("0"))


def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """Del inicio del primer día al inicio del día siguiente al último, en hora de Lima."""
    first = timezone.make_aware(datetime.combine(start, time.min))
    after = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min))
    return first, after


def _net(tx: Transaction, account: Account) -> Decimal:
    """Efecto de la operación sobre el saldo de la cuenta (abono positivo, cargo negativo)."""
    if tx.source_account_id == account.pk:
        return -(tx.amount + tx.fee)
    return tx.destination_amount or tx.amount


def _description(tx: Transaction, account: Account) -> str:
    label = tx.get_kind_display()
    text = tx.concept or f"{label[:1].upper()}{label[1:]}"
    if tx.source_account_id == account.pk:
        counterpart = (
            tx.destination_account.number
            if tx.destination_account_id
            else tx.external_destination_number
        )
    else:
        counterpart = tx.source_account.number if tx.source_account_id else None
    if counterpart:
        text += f" · {mask(counterpart)}"
    return text


def build_statement(account: Account, *, start: date, end: date) -> Statement:
    first, after = _bounds(start, end)
    movements = (
        Transaction.objects.filter(Q(source_account=account) | Q(destination_account=account))
        .filter(status__in=APPLIED)
        .select_related("source_account", "destination_account")
    )
    later = movements.filter(created_at__gte=after)
    closing = account.balance - sum((_net(tx, account) for tx in later), Decimal("0"))

    in_period = list(
        movements.filter(created_at__gte=first, created_at__lt=after).order_by("created_at", "pk")
    )
    opening = closing - sum((_net(tx, account) for tx in in_period), Decimal("0"))

    lines = []
    balance = opening
    for tx in in_period:
        net = _net(tx, account)
        balance += net
        lines.append(
            Line(
                tx=tx,
                date=timezone.localtime(tx.created_at),
                description=_description(tx, account),
                debit=-net if net < 0 else None,
                credit=net if net > 0 else None,
                balance=balance,
            )
        )
    return Statement(
        account=account,
        start=start,
        end=end,
        opening_balance=opening,
        closing_balance=closing,
        lines=lines,
    )


# --- PDF ----------------------------------------------------------------------

_INK = colors.HexColor("#19191a")
_CYAN = colors.HexColor("#1f8fa3")
_MUTED = colors.HexColor("#6b6b70")
_RULE = colors.HexColor("#d9d9de")

_BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=8.5, leading=11, textColor=_INK)
_SMALL = ParagraphStyle("small", parent=_BASE, fontSize=7.5, leading=9.5, textColor=_MUTED)
_TITLE = ParagraphStyle("title", parent=_BASE, fontName="Helvetica-Bold", fontSize=15, leading=18)
_LABEL = ParagraphStyle("label", parent=_SMALL, fontName="Helvetica-Bold")


def _money(amount: Decimal | None, currency: str) -> str:
    if amount is None:
        return ""
    symbol = {"PEN": "S/", "USD": "US$"}.get(currency, currency)
    return f"{symbol} {amount:,.2f}"


def _client_block(statement: Statement, user) -> Table:
    account = statement.account
    rows = [
        [
            Paragraph("Cliente", _LABEL),
            Paragraph(user.full_name or user.email, _BASE),
            Paragraph("Cuenta", _LABEL),
            Paragraph(f"Ahorros en {'dólares' if account.currency == 'USD' else 'soles'}", _BASE),
        ],
        [
            Paragraph("DNI", _LABEL),
            Paragraph(user.dni or "-", _BASE),
            Paragraph("Número / CCI", _LABEL),
            Paragraph(account.number, _BASE),
        ],
        [
            Paragraph("Correo", _LABEL),
            Paragraph(user.email, _BASE),
            Paragraph("Periodo", _LABEL),
            Paragraph(f"{statement.start:%d/%m/%Y} al {statement.end:%d/%m/%Y}", _BASE),
        ],
    ]
    table = Table(rows, colWidths=[22 * mm, 68 * mm, 26 * mm, 64 * mm])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return table


def _summary_block(statement: Statement) -> Table:
    currency = statement.account.currency
    labels = ["Saldo inicial", "Abonos", "Cargos", "Saldo final"]
    values = [
        _money(statement.opening_balance, currency),
        f"+ {_money(statement.total_credits, currency)}",
        f"- {_money(statement.total_debits, currency)}",
        _money(statement.closing_balance, currency),
    ]
    table = Table([labels, values], colWidths=[45 * mm] * 4)
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, 0), "Helvetica", 7.5),
                ("TEXTCOLOR", (0, 0), (-1, 0), _MUTED),
                ("FONT", (0, 1), (-1, 1), "Helvetica-Bold", 11),
                ("TEXTCOLOR", (-1, 1), (-1, 1), _CYAN),
                ("BOX", (0, 0), (-1, -1), 0.6, _RULE),
                ("LINEBEFORE", (1, 0), (-1, -1), 0.6, _RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def _movements_block(statement: Statement) -> Table | Paragraph:
    if not statement.lines:
        return Paragraph("No hubo movimientos en este periodo.", _BASE)
    currency = statement.account.currency
    rows = [["Fecha", "Descripción", "Cargo", "Abono", "Saldo"]]
    for line in statement.lines:
        rows.append(
            [
                Paragraph(f"{line.date:%d/%m/%Y}<br/>{line.date:%H:%M}", _SMALL),
                Paragraph(
                    f"{_escape(line.description)}<br/>"
                    f"<font color='#6b6b70' size='7'>{line.tx.operation_code}</font>",
                    _BASE,
                ),
                _money(line.debit, currency),
                _money(line.credit, currency),
                _money(line.balance, currency),
            ]
        )
    table = Table(rows, colWidths=[20 * mm, 82 * mm, 26 * mm, 26 * mm, 26 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BACKGROUND", (0, 0), (-1, 0), _INK),
                ("FONT", (2, 1), (-1, -1), "Helvetica", 8.5),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, _RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_statement(statement: Statement, user) -> bytes:
    buffer = BytesIO()
    generated = timezone.localtime()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=18 * mm,
        title=f"Estado de cuenta {mask(statement.account.number)} "
        f"{statement.start:%d-%m-%Y} al {statement.end:%d-%m-%Y}",
        author="Luma Bank",
    )

    def _footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(_MUTED)
        canvas.drawString(
            15 * mm,
            10 * mm,
            f"Luma Bank · Estado de cuenta generado el {generated:%d/%m/%Y a las %H:%M}",
        )
        canvas.drawRightString(A4[0] - 15 * mm, 10 * mm, f"Página {document.page}")
        canvas.restoreState()

    story = [
        Paragraph("Luma Bank", _TITLE),
        Paragraph("Estado de cuenta", _SMALL),
        Spacer(1, 6 * mm),
        _client_block(statement, user),
        Spacer(1, 5 * mm),
        _summary_block(statement),
        Spacer(1, 6 * mm),
        Paragraph(f"Movimientos ({len(statement.lines)})", _LABEL),
        Spacer(1, 2 * mm),
        _movements_block(statement),
        Spacer(1, 6 * mm),
        Paragraph(
            "Los intereses se capitalizan al cierre de cada mes. Este documento es una "
            "constancia de los movimientos registrados en tu cuenta durante el periodo.",
            _SMALL,
        ),
    ]
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
