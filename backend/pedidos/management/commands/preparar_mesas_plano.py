import hashlib
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import Count

from pedidos.models import Mesa


TABLE_COUNTS = {
    Mesa.Zona.SALON: 39,
    Mesa.Zona.VEREDA_A: 16,
    Mesa.Zona.VEREDA_B: 20,
    Mesa.Zona.CALLE_SAN_MARTIN: 14,
}


def verify_backup(path, expected_hash, database, restored):
    if not path or not expected_hash or not database or not restored:
        raise CommandError(
            "Para escribir se requieren --respaldo, --sha256, --base-respaldada "
            "y --confirmar-restauracion."
        )
    if database != connection.settings_dict["NAME"]:
        raise CommandError("La base respaldada no coincide con la base conectada.")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash):
        raise CommandError("El SHA-256 debe tener 64 caracteres hexadecimales.")
    digest = hashlib.sha256()
    size = 0
    try:
        with Path(path).open("rb") as backup:
            while chunk := backup.read(1024 * 1024):
                digest.update(chunk)
                size += len(chunk)
    except OSError as exc:
        raise CommandError(f"No se pudo leer el respaldo: {exc}") from exc
    if not size or digest.hexdigest() != expected_hash.lower():
        raise CommandError("El respaldo está vacío o su SHA-256 no coincide.")


class Command(BaseCommand):
    help = "Resume o agrega las mesas declaradas del plano sin modificar mesas existentes."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true", help="Escribir las mesas faltantes.")
        parser.add_argument("--respaldo", help="Ruta al respaldo completo verificado.")
        parser.add_argument("--sha256", help="SHA-256 del respaldo verificado.")
        parser.add_argument("--base-respaldada", help="Nombre de la base respaldada.")
        parser.add_argument(
            "--confirmar-restauracion",
            action="store_true",
            help="Confirmar que el respaldo fue restaurado y verificado independientemente.",
        )

    def summarize(self):
        duplicates = list(
            Mesa.objects.values("zona", "numero")
            .annotate(total=Count("id"))
            .filter(total__gt=1)
            .order_by("zona", "numero")
        )
        if duplicates:
            raise CommandError(f"Hay mesas duplicadas por zona y número: {duplicates}")
        existing = set(Mesa.objects.values_list("zona", "numero"))
        expected = {
            (zone, number)
            for zone, count in TABLE_COUNTS.items()
            for number in range(1, count + 1)
        }
        for zone, count in TABLE_COUNTS.items():
            found = sum((zone, number) in existing for number in range(1, count + 1))
            extra = sum(z == zone and (z, number) not in expected for z, number in existing)
            self.stdout.write(
                f"{zone}: declaradas={count}, existentes={found}, "
                f"faltantes={count - found}, fuera_del_plano={extra}"
            )
        unknown = sorted((zone, number) for zone, number in existing if zone not in TABLE_COUNTS)
        if unknown:
            self.stdout.write(f"Zonas no configuradas: {unknown}")
        missing = expected - existing
        self.stdout.write(
            f"TOTAL: declaradas={len(expected)}, existentes={len(expected & existing)}, "
            f"faltantes={len(missing)}"
        )
        self.stdout.write("Duplicados por zona y número: 0")
        return missing

    def handle(self, *args, **options):
        self.stdout.write("DRY-RUN: no se modifican mesas.")
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            self.summarize()

        if not options["aplicar"]:
            return

        verify_backup(
            options["respaldo"], options["sha256"],
            options["base_respaldada"], options["confirmar_restauracion"],
        )
        if not MigrationRecorder(connection).migration_qs.filter(
            app="pedidos", name="0020_mesa_calle_san_martin"
        ).exists():
            raise CommandError("La migración 0020 de mesas debe aplicarse antes de la carga.")

        with transaction.atomic():
            missing = self.summarize()
            created = 0
            for zone, number in sorted(missing):
                _, was_created = Mesa.objects.get_or_create(zona=zone, numero=number)
                created += was_created
            remaining = self.summarize()
            if remaining:
                raise CommandError("Quedan mesas declaradas sin crear; se revierte la carga.")
        self.stdout.write(self.style.SUCCESS(f"Mesas nuevas: {created}."))
