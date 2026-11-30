"""HU17: las notificaciones de operaciones registran cuándo salió su correo."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0005_modelo_v3"),
    ]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="emailed_at",
            field=models.DateTimeField(
                blank=True, db_column="fecha_envio_correo", null=True, verbose_name="correo enviado"
            ),
        ),
        migrations.AlterField(
            model_name="notification",
            name="kind",
            field=models.CharField(
                choices=[
                    ("security", "seguridad"),
                    ("transfer", "transferencia"),
                    ("card", "tarjeta"),
                    ("loan", "préstamo"),
                    ("operation", "operación"),
                    ("system", "sistema"),
                ],
                db_column="tipo",
                max_length=16,
            ),
        ),
    ]
