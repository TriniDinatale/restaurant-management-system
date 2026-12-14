import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pedidos", "0018_cuenta_tipo_pedido_clave_idempotencia_delivery_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="preparacionpedidosector",
            name="estado_ticket",
            field=models.CharField(
                max_length=12,
                choices=[
                    ("HISTORICO", "Anterior al sistema de tickets"),
                    ("PENDIENTE", "Pendiente"),
                    ("ENVIANDO", "Enviando"),
                    ("INCIERTO", "Resultado incierto"),
                    ("IMPRESO", "Impreso"),
                    ("OMITIDO", "Sin impresión"),
                ],
                default="HISTORICO",
            ),
        ),
        migrations.AlterField(
            model_name="preparacionpedidosector",
            name="estado_ticket",
            field=models.CharField(
                max_length=12,
                choices=[
                    ("HISTORICO", "Anterior al sistema de tickets"),
                    ("PENDIENTE", "Pendiente"),
                    ("ENVIANDO", "Enviando"),
                    ("INCIERTO", "Resultado incierto"),
                    ("IMPRESO", "Impreso"),
                    ("OMITIDO", "Sin impresión"),
                ],
                default="PENDIENTE",
            ),
        ),
        migrations.AddField(
            model_name="preparacionpedidosector", name="ticket_intento",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="preparacionpedidosector", name="ticket_contenido",
            field=models.JSONField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="preparacionpedidosector", name="ticket_revisado_por",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="tickets_revisados", to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="preparacionpedidosector", name="ticket_revisado_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="preparacionpedidosector", name="ticket_revision",
            field=models.TextField(blank=True, default=""),
        ),
    ]
