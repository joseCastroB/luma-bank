"""HU19: la bitácora de auditoría es de solo inserción y detecta alteraciones."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import DatabaseError, connection, transaction

from apps.accounts.audit_chain import GENESIS, compute_hash
from apps.accounts.models import AuditLog


def _registro(accion="prueba.accion", **meta):
    return AuditLog.objects.create(action=accion, entity="prueba", entity_id="1", metadata=meta)


@pytest.mark.django_db
class TestCadena:
    def test_cada_registro_se_encadena_con_el_anterior(self):
        primero, segundo, tercero = _registro(), _registro(), _registro(monto="10.00")
        assert primero.previous_hash == GENESIS
        assert segundo.previous_hash == primero.hash
        assert tercero.previous_hash == segundo.hash
        assert len({primero.hash, segundo.hash, tercero.hash}) == 3

    def test_el_hash_coincide_con_lo_guardado_en_la_base(self):
        """La IP y el JSON pasan por la base: recalcular desde ella da el mismo hash."""
        registro = AuditLog.objects.create(
            action="prueba",
            ip_address="::ffff:192.0.2.1",
            metadata={"b": 2, "a": "ñandú", "lista": [1, 2]},
        )
        desde_la_base = AuditLog.objects.get(pk=registro.pk)
        assert compute_hash(desde_la_base, desde_la_base.previous_hash) == desde_la_base.hash

    def test_verificar_bitacora_integra(self):
        for _ in range(3):
            _registro()
        salida = StringIO()
        call_command("verificar_bitacora", stdout=salida)
        assert "Bitácora íntegra: 3 registros verificados." in salida.getvalue()


@pytest.mark.django_db
class TestSoloInsercion:
    def test_no_se_modifica_desde_django(self):
        registro = _registro()
        registro.action = "otra"
        with pytest.raises(PermissionError):
            registro.save()
        with pytest.raises(PermissionError):
            AuditLog.objects.filter(pk=registro.pk).update(action="otra")

    def test_no_se_borra_desde_django(self):
        registro = _registro()
        with pytest.raises(PermissionError):
            registro.delete()
        with pytest.raises(PermissionError):
            AuditLog.objects.all().delete()
        assert AuditLog.objects.filter(pk=registro.pk).exists()

    def test_no_se_crean_en_bloque_sin_encadenar(self):
        with pytest.raises(PermissionError):
            AuditLog.objects.bulk_create([AuditLog(action="x")])

    @pytest.mark.parametrize(
        "sql",
        [
            "UPDATE bitacora_auditoria SET accion = 'alterada' WHERE id = %s",
            "DELETE FROM bitacora_auditoria WHERE id = %s",
        ],
    )
    def test_la_base_rechaza_update_y_delete_con_sql_directo(self, sql):
        registro = _registro()
        with pytest.raises(DatabaseError, match="solo insercion"):
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql, [registro.pk])
        assert AuditLog.objects.get(pk=registro.pk).action == "prueba.accion"

    def test_si_alguien_salta_el_trigger_la_verificacion_lo_detecta(self):
        """Un dueño de la base puede desactivar el trigger, pero la cadena lo delata."""
        _registro()
        alterado = _registro(monto="10.00")
        _registro()
        with connection.cursor() as cursor:
            # Como haría un superusuario de Postgres: los triggers dejan de dispararse.
            cursor.execute("SET session_replication_role = replica")
            cursor.execute(
                'UPDATE bitacora_auditoria SET metadatos = \'{"monto": "99999.00"}\' WHERE id = %s',
                [alterado.pk],
            )
            cursor.execute("SET session_replication_role = DEFAULT")
        with pytest.raises(CommandError, match=f"se rompe en el registro {alterado.pk}"):
            call_command("verificar_bitacora", stdout=StringIO())

    def test_un_usuario_con_historial_no_se_borra(self, django_user_model):
        from django.db.models import ProtectedError

        usuario = django_user_model.objects.create_user(username="u", email="u@example.com")
        AuditLog.objects.create(user=usuario, action="prueba")
        with pytest.raises(ProtectedError):
            usuario.delete()
