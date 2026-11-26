from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("pedidos", "0016_cierre_recaudacion_mozo"),
    ]

    operations = [
        migrations.AddField(
            model_name="turno",
            name="cierre_general",
            field=models.JSONField(blank=True, editable=False, null=True),
        ),
    ]
