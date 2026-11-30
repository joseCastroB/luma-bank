"""HU17: cada operación monetaria completada avisa por correo en menos de un minuto."""

from datetime import timedelta
from decimal import Decimal
from io import StringIO
from smtplib import SMTPException

import pytest
from django.core import mail
from django.core.management import call_command
from django.urls import reverse

from apps.accounts.models import Notification
from apps.banking import notifications
from apps.banking.models import Transaction
from apps.banking.services import settle
from apps.cards.services import authorize_purchase, issue_virtual_card

CCI_EXTERNO = "00219300123456789012"


@pytest.fixture
def ejecutar_al_confirmar(django_capture_on_commit_callbacks):
    """Las pruebas corren dentro de una transacción: ejecuta los on_commit al salir."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


def _propia(api, origen, destino, monto="100.00"):
    return api.post(
        reverse("banking:transfer-own"),
        {"source_number": origen.number, "destination_number": destino.number, "amount": monto},
        format="json",
    )


def _tercero(api, origen, cci, monto="100.00", **extra):
    return api.post(
        reverse("banking:transfer-third-party"),
        {"source_number": origen.number, "destination_cci": cci, "amount": monto, **extra},
        format="json",
    )


@pytest.mark.django_db
class TestCorreoPorOperacion:
    def test_transferencia_propia_avisa_una_vez_con_cargo_y_abono(
        self, api, cliente, cuenta_pen, cuenta_pen_2, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            resp = _propia(api, cuenta_pen, cuenta_pen_2)
        assert resp.status_code == 201

        assert len(mail.outbox) == 1
        correo = mail.outbox[0]
        assert correo.to == [cliente.email]
        assert correo.subject == "Luma Bank: Transferiste S/ 100.00 entre tus cuentas"
        assert f"Cargo de S/ 100.00 en tu cuenta ****{cuenta_pen.number[-4:]}" in correo.body
        assert "Saldo: S/ 900.00" in correo.body
        assert f"Abono de S/ 100.00 en tu cuenta ****{cuenta_pen_2.number[-4:]}" in correo.body
        assert resp.json()["operation_code"] in correo.body
        assert "Hola, Ana." in correo.body

        aviso = Notification.objects.get()
        assert aviso.user == cliente
        assert aviso.kind == Notification.Kind.TRANSFER
        assert aviso.transaction.operation_code == resp.json()["operation_code"]

    def test_el_correo_sale_en_menos_de_un_minuto(
        self, api, cuenta_pen, cuenta_pen_2, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            _propia(api, cuenta_pen, cuenta_pen_2)
        aviso = Notification.objects.select_related("transaction").get()
        assert aviso.emailed_at is not None
        demora = aviso.emailed_at - aviso.transaction.completed_at
        assert timedelta(0) <= demora < timedelta(minutes=1)

    def test_nunca_muestra_numeros_de_cuenta_completos(
        self, api, cuenta_pen, cuenta_pen_2, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            _propia(api, cuenta_pen, cuenta_pen_2)
        correo = mail.outbox[0]
        for numero in (cuenta_pen.number, cuenta_pen_2.number):
            assert numero not in correo.body
            assert numero not in correo.subject

    def test_a_tercero_de_luma_avisa_a_quien_envia_y_a_quien_recibe(
        self, api, cliente, otro_cliente, cuenta_pen, cuenta_ajena, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            resp = _tercero(api, cuenta_pen, cuenta_ajena.number, monto="80.00")
        assert resp.status_code == 201

        por_destinatario = {m.to[0]: m for m in mail.outbox}
        assert set(por_destinatario) == {cliente.email, otro_cliente.email}
        enviado = por_destinatario[cliente.email]
        recibido = por_destinatario[otro_cliente.email]
        assert (
            f"Transferiste S/ 80.00 a la cuenta ****{cuenta_ajena.number[-4:]}" in enviado.subject
        )
        assert f"Recibiste S/ 80.00 de la cuenta ****{cuenta_pen.number[-4:]}" in recibido.subject
        assert "Abono de S/ 80.00" in recibido.body
        # Quien recibe no ve el saldo de quien envía.
        assert "Saldo: S/ 920.00" not in recibido.body
        assert Notification.objects.filter(user=otro_cliente).count() == 1

    def test_interbancaria_muestra_banco_y_comision(
        self, api, cliente, cuenta_pen, settings, ejecutar_al_confirmar
    ):
        settings.INTERBANK_FEE = Decimal("3.50")
        with ejecutar_al_confirmar():
            resp = _tercero(api, cuenta_pen, CCI_EXTERNO, holder="Carla Ríos", bank="Otro Banco")
        assert resp.status_code == 201
        [correo] = mail.outbox
        assert "Transferiste S/ 100.00 a Otro Banco ****9012" in correo.subject
        assert "Cargo de S/ 103.50" in correo.body
        assert "Comisión: S/ 3.50." in correo.body

    def test_conversion_indica_lo_abonado_y_el_tipo_de_cambio(
        self, api, cuenta_pen, cuenta_usd, tipo_cambio, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            resp = api.post(
                reverse("banking:exchange"),
                {
                    "source_number": cuenta_pen.number,
                    "destination_number": cuenta_usd.number,
                    "amount": "350.00",
                },
                format="json",
            )
        assert resp.status_code == 201
        [correo] = mail.outbox
        assert correo.subject == "Luma Bank: Convertiste S/ 350.00 a US$ 100.00"
        assert "Abono de US$ 100.00" in correo.body
        assert "Tipo de cambio aplicado: 3.5000." in correo.body
        assert Notification.objects.get().kind == Notification.Kind.OPERATION

    def test_compra_con_tarjeta_aprobada_avisa(self, cliente, cuenta_pen, ejecutar_al_confirmar):
        tarjeta = issue_virtual_card(cliente, account_number=cuenta_pen.number)
        with ejecutar_al_confirmar():
            authorize_purchase(tarjeta, merchant="Cine Estrella", amount=Decimal("25.00"))
        [correo] = mail.outbox
        assert correo.subject == "Luma Bank: Compra de S/ 25.00 con tu tarjeta"
        assert "Cine Estrella" in correo.body
        assert Notification.objects.get().kind == Notification.Kind.CARD

    def test_deposito_e_intereses_avisan(self, cuenta_pen, ejecutar_al_confirmar):
        with ejecutar_al_confirmar():
            settle(kind=Transaction.Kind.DEPOSIT, amount=Decimal("50"), destination=cuenta_pen)
            settle(kind=Transaction.Kind.INTEREST, amount=Decimal("1.25"), destination=cuenta_pen)
        asuntos = [m.subject for m in mail.outbox]
        assert asuntos == [
            "Luma Bank: Recibiste un depósito de S/ 50.00",
            "Luma Bank: Abonamos S/ 1.25 de intereses a tu cuenta",
        ]


@pytest.mark.django_db
class TestSinCorreo:
    def test_una_operacion_fallida_no_avisa(
        self, api, cuenta_pen, cuenta_pen_2, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            resp = _propia(api, cuenta_pen, cuenta_pen_2, monto="5000.00")
        assert resp.status_code == 409
        assert mail.outbox == []
        assert not Notification.objects.exists()

    def test_una_compra_rechazada_no_avisa(self, cliente, cuenta_pen, ejecutar_al_confirmar):
        tarjeta = issue_virtual_card(cliente, account_number=cuenta_pen.number)
        with ejecutar_al_confirmar():
            authorize_purchase(tarjeta, merchant="Muy cara", amount=Decimal("5000.00"))
        assert mail.outbox == []
        assert not Notification.objects.exists()

    def test_sin_notify_no_registra_nada(self, cuenta_pen, ejecutar_al_confirmar):
        with ejecutar_al_confirmar():
            settle(
                kind=Transaction.Kind.DEPOSIT,
                amount=Decimal("1"),
                destination=cuenta_pen,
                notify=False,
            )
        assert mail.outbox == []
        assert not Notification.objects.exists()

    def test_correos_apagados_dejan_el_aviso_pendiente(
        self, api, cuenta_pen, cuenta_pen_2, settings, ejecutar_al_confirmar
    ):
        settings.OPERATION_EMAILS_ENABLED = False
        with ejecutar_al_confirmar():
            _propia(api, cuenta_pen, cuenta_pen_2)
        assert mail.outbox == []
        assert Notification.objects.get().emailed_at is None


@pytest.mark.django_db
class TestFalloDeCorreo:
    def test_un_smtp_caido_no_deshace_la_operacion(
        self, api, cuenta_pen, cuenta_pen_2, monkeypatch, caplog, ejecutar_al_confirmar
    ):
        def _caido(*args, **kwargs):
            raise SMTPException("servidor caído")

        monkeypatch.setattr(notifications, "send_mail", _caido)
        with ejecutar_al_confirmar():
            resp = _propia(api, cuenta_pen, cuenta_pen_2)

        assert resp.status_code == 201
        assert Transaction.objects.filter(status=Transaction.Status.COMPLETED).count() == 1
        assert Notification.objects.get().emailed_at is None
        assert "No se pudo enviar la notificación" in caplog.text

    def test_reenviar_no_duplica_lo_ya_enviado(
        self, api, cuenta_pen, cuenta_pen_2, ejecutar_al_confirmar
    ):
        with ejecutar_al_confirmar():
            _propia(api, cuenta_pen, cuenta_pen_2)
        aviso = Notification.objects.get()
        assert notifications.send_emails([aviso.pk]) == 0
        assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_preparar_e2e_no_envia_correos(settings, ejecutar_al_confirmar):
    settings.DEBUG = True
    with ejecutar_al_confirmar():
        call_command("preparar_e2e", stdout=StringIO())
    assert mail.outbox == []
    assert not Notification.objects.exists()
