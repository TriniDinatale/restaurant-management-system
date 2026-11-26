from collections.abc import Mapping
from decimal import Decimal
import hashlib
import json

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import IntegrityError, models, transaction
from django.db.models import Exists, F, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from usuarios.models import User

from .models import (
    AvisoRetiro,
    CierreRecaudacionMozo,
    CobroCuenta,
    Cuenta,
    DetallePedido,
    ImporteCierreRecaudacionMozo,
    ImportePagoCuenta,
    Mesa,
    PreparacionPedidoSector,
    Sector,
    SolicitudCancelacionDetalle,
    Turno,
)


class CierreRecaudacionConflict(ValidationError):
    """La operación contradice el estado actual o una clave ya utilizada."""


def turno_abierto_bloqueado():
    return (
        Turno.objects.select_for_update()
        .filter(estado=Turno.Estado.ABIERTO)
        .first()
    )


def validar_mozo_sin_cierre(turno, mozo_id):
    if turno and CierreRecaudacionMozo.objects.filter(
        turno=turno, mozo_id=mozo_id,
    ).exists():
        raise CierreRecaudacionConflict(
            "El mozo ya confirmó su cierre de recaudación en este turno."
        )


def resumen_cierre_general(turno):
    pendientes = Cuenta.objects.filter(
        Q(estado=Cuenta.Estado.ABIERTA) | Q(cobro__isnull=True)
    ).select_related("mesa", "mozo_responsable").order_by("pk")
    mozo_ids = CobroCuenta.objects.filter(turno=turno).exclude(
        mozo_id__in=CierreRecaudacionMozo.objects.filter(
            turno=turno
        ).values("mozo_id")
    ).values_list("mozo_id", flat=True).distinct()
    mozos = User.objects.filter(pk__in=mozo_ids).order_by(
        "last_name", "first_name", "username", "pk"
    )
    esperados = dict.fromkeys(CobroCuenta.Medio.values, Decimal("0.00"))
    for item in ImportePagoCuenta.objects.filter(cobro__turno=turno).values(
        "medio"
    ).annotate(total=Sum("importe")):
        if item["medio"] not in esperados:
            raise ValidationError("Hay un cobro con un medio de pago inválido.")
        esperados[item["medio"]] = item["total"]
    declarados = dict.fromkeys(CobroCuenta.Medio.values, Decimal("0.00"))
    for cierre in CierreRecaudacionMozo.objects.filter(turno=turno).prefetch_related("importes"):
        importes = {importe.medio: importe for importe in cierre.importes.all()}
        if set(importes) != set(CobroCuenta.Medio.values):
            raise ValidationError("Un cierre individual no contiene los tres medios de pago.")
        for medio in CobroCuenta.Medio.values:
            declarados[medio] += importes[medio].importe_declarado
    importes = {
        "esperados": {medio: str(valor) for medio, valor in esperados.items()},
        "declarados": {medio: str(valor) for medio, valor in declarados.items()},
    }
    revision = hashlib.sha256(
        json.dumps(importes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "cuentas_pendientes": [
            {
                "id": cuenta.pk,
                "mesa": cuenta.mesa.identificacion,
                "mozo": (
                    cuenta.mozo_responsable.get_full_name().strip()
                    or cuenta.mozo_responsable.username
                ) if cuenta.mozo_responsable else None,
                "estado": cuenta.estado,
            }
            for cuenta in pendientes
        ],
        "mozos_pendientes": [
            {"id": mozo.pk, "nombre": mozo.get_full_name().strip() or mozo.username}
            for mozo in mozos
        ],
        **importes,
        "revision": revision,
    }


def confirmar_cierre_general(*, turno_id, confirmado_por, revision):
    with transaction.atomic():
        # Todas las operaciones de cuenta toman Mesa antes que Turno.
        list(Mesa.objects.select_for_update().order_by("pk").values_list("pk", flat=True))
        turno = Turno.objects.select_for_update().get(pk=turno_id)
        if turno.estado == Turno.Estado.CERRADO:
            if (
                turno.cierre_general is not None
                and turno.cerrado_por_id == confirmado_por.pk
                and (
                    "revision" not in turno.cierre_general
                    or turno.cierre_general["revision"] == revision
                )
            ):
                return turno
            raise CierreRecaudacionConflict("El turno ya está cerrado.")
        resumen = resumen_cierre_general(turno)
        if resumen["cuentas_pendientes"] or resumen["mozos_pendientes"]:
            raise CierreRecaudacionConflict(
                "Hay cuentas sin cobrar o cerrar, o mozos con cierre individual pendiente."
            )
        if resumen["revision"] != revision:
            raise CierreRecaudacionConflict(
                "La recaudación cambió. Revisá los importes actualizados."
            )
        diferencias = {
            medio: str(
                Decimal(resumen["declarados"][medio]) - Decimal(resumen["esperados"][medio])
            )
            for medio in CobroCuenta.Medio.values
        }
        turno.cierre_general = {
            "esperados": resumen["esperados"],
            "declarados": resumen["declarados"],
            "diferencias": diferencias,
            "revision": revision,
        }
        turno.estado = Turno.Estado.CERRADO
        turno.fecha_cierre = timezone.now()
        turno.cerrado_por = confirmado_por
        turno.save(update_fields=["cierre_general", "estado", "fecha_cierre", "cerrado_por"])
        return turno


def confirmar_cierre_recaudacion_mozo(
    *, mozo, confirmado_por, clave_idempotencia, importes_declarados,
    observaciones="",
):
    """Confirma un cierre; los reintentos idénticos devuelven el original.

    importes_declarados es un mapeo con exactamente los tres medios. Un mozo
    sin actividad no necesita llamar a este servicio, aunque puede hacerlo.
    """
    clave = models.UUIDField().clean(clave_idempotencia, None)
    if not isinstance(importes_declarados, Mapping) or set(importes_declarados) != set(
        CobroCuenta.Medio.values
    ):
        raise ValidationError(
            {"importes_declarados": "Ingresá exactamente los tres medios de pago."}
        )
    campo_importe = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0"))],
    )
    declarados = {
        medio: campo_importe.clean(importes_declarados[medio], None)
        for medio in CobroCuenta.Medio.values
    }
    if not isinstance(observaciones, str):
        raise ValidationError({"observaciones": "Debe ser texto."})
    mozo_actual = User.objects.filter(pk=mozo.pk, rol=User.Rol.MOZO).first()
    barra_actual = User.objects.filter(
        pk=confirmado_por.pk, rol=User.Rol.BARRA, sector__nombre=Sector.Nombre.BARRA,
    ).first()
    if mozo_actual is None or barra_actual is None:
        raise ValidationError("Se requiere un mozo y un usuario de Barra del sector Barra.")

    def existente():
        cierre = (
            CierreRecaudacionMozo.objects.filter(clave_idempotencia=clave)
            .prefetch_related("importes")
            .first()
        )
        if cierre is None:
            return None
        guardados = {
            importe.medio: importe.importe_declarado for importe in cierre.importes.all()
        }
        if (
            cierre.mozo_id != mozo_actual.pk
            or cierre.confirmado_por_id != barra_actual.pk
            or cierre.observaciones != observaciones
            or guardados != declarados
        ):
            raise CierreRecaudacionConflict(
                "La clave de idempotencia ya fue usada con otros datos."
            )
        return cierre

    cierre = existente()
    if cierre is not None:
        return cierre

    try:
        with transaction.atomic():
            turno = turno_abierto_bloqueado()
            cierre = existente()
            if cierre is not None:
                return cierre
            if turno is None:
                raise CierreRecaudacionConflict("No hay un turno abierto.")
            validar_mozo_sin_cierre(turno, mozo_actual.pk)
            if Cuenta.objects.filter(mozo_responsable=mozo_actual).filter(
                Q(estado=Cuenta.Estado.ABIERTA) | Q(cobro__isnull=True),
            ).exists():
                raise CierreRecaudacionConflict(
                    "El mozo tiene cuentas abiertas o pendientes de cobro."
                )

            cobros = CobroCuenta.objects.filter(turno=turno, mozo=mozo_actual)
            esperados = dict.fromkeys(CobroCuenta.Medio.values, Decimal("0.00"))
            for item in (
                ImportePagoCuenta.objects.filter(cobro__in=cobros)
                .values("medio").annotate(total=Sum("importe"))
            ):
                if item["medio"] not in esperados:
                    raise ValidationError("Hay un cobro con un medio de pago inválido.")
                esperados[item["medio"]] = item["total"]
            total_esperado = sum(esperados.values(), Decimal("0.00"))
            total_declarado = sum(declarados.values(), Decimal("0.00"))
            campo_importe.clean(total_esperado, None)
            campo_importe.clean(total_declarado, None)
            cierre = CierreRecaudacionMozo.objects.create(
                turno=turno, mozo=mozo_actual, confirmado_por=barra_actual,
                clave_idempotencia=clave, observaciones=observaciones,
                cantidad_cobros=cobros.count(), total_esperado=total_esperado,
                total_declarado=total_declarado,
                total_diferencia=total_declarado - total_esperado,
            )
            ImporteCierreRecaudacionMozo.objects.bulk_create([
                ImporteCierreRecaudacionMozo(
                    cierre=cierre, medio=medio, importe_esperado=esperados[medio],
                    importe_declarado=declarados[medio],
                    diferencia=declarados[medio] - esperados[medio],
                )
                for medio in CobroCuenta.Medio.values
            ])
            return cierre
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if constraint != "pedidos_cierrerecaudacionmozo_clave_idempotencia_key":
            raise
        cierre = existente()
        if cierre is None:
            raise
        return cierre


def cantidades_cancelacion(detalle):
    cache = getattr(detalle, "_cantidades_cancelacion_cache", None)
    if cache is not None:
        return cache

    canceladas = 0
    pendientes = 0
    for solicitud in detalle.solicitudes_cancelacion.all():
        if solicitud.estado == SolicitudCancelacionDetalle.Estado.ACEPTADA:
            canceladas += solicitud.cantidad
        elif solicitud.estado == SolicitudCancelacionDetalle.Estado.PENDIENTE:
            pendientes += solicitud.cantidad

    cache = {
        "canceladas": canceladas,
        "pendientes": pendientes,
        "vigentes": detalle.cantidad - canceladas,
        "disponibles": detalle.cantidad - canceladas - pendientes,
    }
    detalle._cantidades_cancelacion_cache = cache
    return cache


def cantidad_vigente(detalle):
    return cantidades_cancelacion(detalle)["vigentes"]


def cantidad_disponible_cancelacion(detalle):
    return cantidades_cancelacion(detalle)["disponibles"]


def total_vigente_cuenta(cuenta):
    return sum(
        (
            detalle.precio_unitario * cantidad_vigente(detalle)
            for pedido in cuenta.pedidos.all()
            for detalle in pedido.detalles.all()
        ),
        Decimal("0.00"),
    )


def productos_pendientes_para_cierre(cuenta):
    """Describe los productos vigentes que impiden cobrar y cerrar la cuenta.

    Un producto vigente de BARRA está listo para el cierre cuando su preparación
    está LISTO y existe el aviso de retiro de BARRA. Los productos de PIZZA y
    PLATOS no pasan por una pantalla de cocina: les basta el aviso de retiro de
    COCINA, que Barra confirma manualmente al verificarlos físicamente.
    """
    estados_preparacion = {
        (prep.pedido_id, prep.sector_id): prep.estado
        for prep in PreparacionPedidoSector.objects.filter(
            pedido__cuenta=cuenta,
        )
    }
    retiros_habilitados = set(
        AvisoRetiro.objects.filter(
            pedido__cuenta=cuenta,
            origen__isnull=False,
        ).values_list("pedido_id", "origen")
    )
    detalles = (
        DetallePedido.objects.filter(pedido__cuenta=cuenta)
        .select_related("producto", "sector_destino")
        .prefetch_related("solicitudes_cancelacion")
        .order_by("pedido_id", "pk")
    )

    pendientes = []
    for detalle in detalles:
        cantidad = cantidad_vigente(detalle)
        if cantidad <= 0:
            continue
        origen = origen_entrega(detalle)
        retiro_habilitado = (
            origen is not None
            and (detalle.pedido_id, origen) in retiros_habilitados
        )
        if origen == AvisoRetiro.Origen.COCINA:
            if retiro_habilitado:
                continue
            motivo = "sin retiro habilitado por Barra"
        else:
            estado = estados_preparacion.get(
                (detalle.pedido_id, detalle.sector_destino_id),
            )
            if estado != PreparacionPedidoSector.Estado.LISTO:
                motivo = (
                    "en preparación"
                    if estado == PreparacionPedidoSector.Estado.EN_PREPARACION
                    else "pendiente de preparación"
                )
            elif not retiro_habilitado:
                motivo = "listo, sin retiro habilitado por Barra"
            else:
                continue
        pendientes.append(
            f"Pedido {detalle.pedido_id}: {cantidad} x "
            f"{detalle.producto.nombre} ({motivo})"
        )
    return pendientes


def origen_entrega(detalle):
    if detalle.sector_destino.nombre == Sector.Nombre.BARRA:
        return AvisoRetiro.Origen.BARRA
    if detalle.sector_destino.nombre in {
        Sector.Nombre.PIZZA,
        Sector.Nombre.PLATOS,
    }:
        return AvisoRetiro.Origen.COCINA
    return None


def estado_entrega(detalle):
    if cantidad_vigente(detalle) == 0:
        return "CANCELADO"

    origen = origen_entrega(detalle)
    if origen is None:
        return "PENDIENTE"

    avisos = detalle.pedido.avisos_retiro.all()
    if any(aviso.origen == origen for aviso in avisos):
        return "RETIRO_HABILITADO"
    return "PENDIENTE"


def resumen_detalle_consumo(detalle):
    cantidades = cantidades_cancelacion(detalle)
    estado = estado_entrega(detalle)
    disponibles = cantidades["disponibles"]
    if estado == "RETIRO_HABILITADO":
        disponibles = 0
    return {
        **cantidades,
        "estado_entrega": estado,
        "puede_solicitar_cancelacion": (
            estado != "RETIRO_HABILITADO" and disponibles > 0
        ),
        "cantidad_disponible_cancelacion": disponibles,
    }


def detalles_vigentes_de_origen(pedido, origen, *, lock=False):
    sectores = {
        AvisoRetiro.Origen.BARRA: {Sector.Nombre.BARRA},
        AvisoRetiro.Origen.COCINA: {
            Sector.Nombre.PIZZA,
            Sector.Nombre.PLATOS,
        },
    }.get(origen, set())
    queryset = DetallePedido.objects.filter(
        pedido=pedido,
        sector_destino__nombre__in=sectores,
    ).select_related("sector_destino").order_by("pk")
    if lock:
        queryset = queryset.select_for_update(of=("self",))
    return [
        detalle
        for detalle in queryset.prefetch_related("solicitudes_cancelacion")
        if cantidad_vigente(detalle) > 0
    ]


def detalles_vigentes_de_sector(pedido, sector_id, *, lock=False):
    queryset = DetallePedido.objects.filter(
        pedido=pedido,
        sector_destino_id=sector_id,
    ).select_related("sector_destino").order_by("pk")
    if lock:
        queryset = queryset.select_for_update(of=("self",))
    return [
        detalle
        for detalle in queryset.prefetch_related("solicitudes_cancelacion")
        if cantidad_vigente(detalle) > 0
    ]


def detalles_vigentes_exist(
    en_pedido="pedido_id",
    en_sector="sector_id",
    sectores=None,
):
    cancelaciones_aceptadas = (
        SolicitudCancelacionDetalle.objects.filter(
            detalle_id=OuterRef("pk"),
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        .values("detalle_id")
        .annotate(total=Sum("cantidad"))
        .values("total")
    )
    detalles = DetallePedido.objects.filter(
        pedido_id=OuterRef(en_pedido),
    )
    if en_sector:
        detalles = detalles.filter(sector_destino_id=OuterRef(en_sector))
    if sectores is not None:
        detalles = detalles.filter(sector_destino__nombre__in=sectores)
    detalles = detalles.annotate(
        cantidad_cancelada=Coalesce(
            Subquery(
                cancelaciones_aceptadas,
                output_field=IntegerField(),
            ),
            Value(0),
            output_field=IntegerField(),
        ),
    ).filter(cantidad__gt=F("cantidad_cancelada"))
    return Exists(detalles)
