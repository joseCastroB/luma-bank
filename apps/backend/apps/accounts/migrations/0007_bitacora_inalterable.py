"""
HU19: bitácora de auditoría inalterable.

1. Encadena con hashes los registros existentes (en orden de id).
2. Hace obligatorias las columnas de la cadena.
3. Un trigger de Postgres rechaza cualquier UPDATE o DELETE sobre la tabla.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from apps.accounts.audit_chain import GENESIS, compute_hash

TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION bitacora_auditoria_inalterable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'La bitacora de auditoria es de solo insercion (% bloqueado)', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER bitacora_auditoria_sin_cambios
    BEFORE UPDATE OR DELETE ON bitacora_auditoria
    FOR EACH ROW EXECUTE FUNCTION bitacora_auditoria_inalterable();
"""

REVERSE_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS bitacora_auditoria_sin_cambios ON bitacora_auditoria;
DROP FUNCTION IF EXISTS bitacora_auditoria_inalterable();
"""


def encadenar_existentes(apps, schema_editor):
    AuditLog = apps.get_model("accounts", "AuditLog")
    previous = GENESIS
    for entry in AuditLog.objects.order_by("pk").iterator():
        entry.previous_hash = previous
        entry.hash = compute_hash(entry, previous)
        AuditLog.objects.filter(pk=entry.pk).update(
            previous_hash=entry.previous_hash, hash=entry.hash
        )
        previous = entry.hash


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0006_notificacion_correo"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="auditlog",
            options={
                "verbose_name": "registro de auditoría",
                "verbose_name_plural": "bitácora de auditoría",
            },
        ),
        migrations.AlterField(
            model_name="auditlog",
            name="user",
            field=models.ForeignKey(
                blank=True,
                db_column="usuario_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="audit_logs",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="auditlog",
            name="previous_hash",
            field=models.CharField(
                db_column="hash_anterior", editable=False, max_length=64, null=True
            ),
        ),
        migrations.AddField(
            model_name="auditlog",
            name="hash",
            field=models.CharField(db_column="hash", editable=False, max_length=64, null=True),
        ),
        migrations.RunPython(encadenar_existentes, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="auditlog",
            name="previous_hash",
            field=models.CharField(
                db_column="hash_anterior",
                editable=False,
                max_length=64,
                verbose_name="hash anterior",
            ),
        ),
        migrations.AlterField(
            model_name="auditlog",
            name="hash",
            field=models.CharField(db_column="hash", editable=False, max_length=64, unique=True),
        ),
        migrations.RunSQL(TRIGGER_SQL, REVERSE_TRIGGER_SQL),
    ]
