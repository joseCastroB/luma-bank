"""HU16: cada consumo guarda si fue una compra por internet."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cards", "0003_tarjeta_virtual"),
    ]

    operations = [
        migrations.AddField(
            model_name="cardtransaction",
            name="is_online",
            field=models.BooleanField(
                db_column="compra_internet", default=False, verbose_name="compra por internet"
            ),
        ),
    ]
