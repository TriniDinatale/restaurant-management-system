import hashlib
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import PropertyMock, patch

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase

from .models import Cuenta, Mesa


class PlanoMesasTests(TestCase):
    def setUp(self):
        self.mesa = Mesa.objects.create(zona=Mesa.Zona.SALON, numero=1)
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)

    def test_numero_puede_repetirse_en_cuatro_zonas_pero_no_en_la_misma(self):
        for zona in (Mesa.Zona.VEREDA_A, Mesa.Zona.VEREDA_B, Mesa.Zona.CALLE_SAN_MARTIN):
            mesa = Mesa(zona=zona, numero=1)
            mesa.full_clean()
            mesa.save()
        with self.assertRaises(ValidationError):
            Mesa(zona=Mesa.Zona.CALLE_SAN_MARTIN, numero=1).full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Mesa.objects.create(zona=Mesa.Zona.CALLE_SAN_MARTIN, numero=1)

    def test_dry_run_no_escribe_y_cuenta_faltantes_y_extras(self):
        Mesa.objects.create(zona=Mesa.Zona.SALON, numero=39)
        Mesa.objects.create(zona=Mesa.Zona.SALON, numero=40)
        output = StringIO()
        call_command("preparar_mesas_plano", stdout=output)
        self.assertIn("SALON: declaradas=39, existentes=2, faltantes=37, fuera_del_plano=1", output.getvalue())
        self.assertIn("CALLE_SAN_MARTIN: declaradas=14, existentes=0, faltantes=14", output.getvalue())
        self.assertIn("TOTAL: declaradas=89, existentes=2, faltantes=87", output.getvalue())
        self.assertEqual(Mesa.objects.count(), 3)

    def test_carga_exige_respaldo_y_es_idempotente_sin_cambiar_historial(self):
        with self.assertRaises(CommandError):
            call_command("preparar_mesas_plano", aplicar=True, stdout=StringIO())
        self.assertEqual(Mesa.objects.count(), 1)

        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory) / "backup"
            backup.write_bytes(b"test backup")
            options = {
                "aplicar": True,
                "respaldo": str(backup),
                "sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
                "base_respaldada": connection.settings_dict["NAME"],
                "confirmar_restauracion": True,
                "stdout": StringIO(),
            }
            for override in (
                {"sha256": "0" * 64},
                {"confirmar_restauracion": False},
                {"base_respaldada": "otra-base"},
            ):
                with self.subTest(override=override), self.assertRaises(CommandError):
                    call_command("preparar_mesas_plano", **{**options, **override})
            self.assertEqual(Mesa.objects.count(), 1)
            with patch.object(MigrationRecorder, "migration_qs", new_callable=PropertyMock) as migrations:
                migrations.return_value.filter.return_value.exists.return_value = False
                with self.assertRaises(CommandError):
                    call_command("preparar_mesas_plano", **options)
                self.assertEqual(Mesa.objects.count(), 1)
                migrations.return_value.filter.return_value.exists.return_value = True
                call_command("preparar_mesas_plano", **options)
                self.assertEqual(Mesa.objects.count(), 89)
                call_command("preparar_mesas_plano", **options)
            self.assertEqual(Mesa.objects.count(), 89)
            self.assertEqual(Mesa.objects.filter(zona=Mesa.Zona.SALON).count(), 39)
            self.assertTrue(Mesa.objects.filter(zona=Mesa.Zona.SALON, numero=39).exists())
            self.assertEqual(Cuenta.objects.get(pk=self.cuenta.pk).mesa_id, self.mesa.pk)
