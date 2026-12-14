from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pedidos", "0019_preparacion_ticket"),
    ]

    operations = [
        migrations.AlterField(
            model_name="mesa",
            name="zona",
            field=models.CharField(
                choices=[
                    ("SALON", "Salón"),
                    ("VEREDA_A", "Vereda A"),
                    ("VEREDA_B", "Vereda B"),
                    ("CALLE_SAN_MARTIN", "Calle San Martín"),
                ],
                default="SALON",
                max_length=16,
            ),
        ),
    ]
