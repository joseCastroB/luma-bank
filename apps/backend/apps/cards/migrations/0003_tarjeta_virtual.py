"""HU15: el cliente congela su tarjeta y los consumos rechazados guardan el motivo."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cards", "0002_modelo_v3"),
    ]

    operations = [
        migrations.AlterField(
            model_name="card",
            name="status",
            field=models.CharField(
                choices=[
                    ("active", "activa"),
                    ("frozen", "congelada"),
                    ("blocked", "bloqueada"),
                    ("expired", "vencida"),
                    ("cancelled", "cancelada"),
                ],
                db_column="estado",
                default="active",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="cardtransaction",
            name="decline_reason",
            field=models.CharField(
                blank=True,
                db_column="motivo_rechazo",
                default="",
                max_length=32,
                verbose_name="motivo de rechazo",
            ),
        ),
    ]
