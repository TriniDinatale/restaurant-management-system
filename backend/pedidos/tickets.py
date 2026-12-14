from itertools import groupby
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from usuarios.models import Sector, User

from .models import Cuenta, PreparacionPedidoSector, SolicitudCancelacionDetalle
from .services import cantidad_vigente


class TicketConflict(ValidationError):
    pass


SECTORES_COCINA = (Sector.Nombre.PIZZA, Sector.Nombre.PLATOS)
ESTADOS_EN_FILA = (
    PreparacionPedidoSector.EstadoTicket.PENDIENTE,
    PreparacionPedidoSector.EstadoTicket.ENVIANDO,
    PreparacionPedidoSector.EstadoTicket.INCIERTO,
)
CAMPOS_TICKET = (
    "estado_ticket", "ticket_intento", "ticket_contenido",
    "ticket_revision", "ticket_revisado_por_id", "ticket_revisado_en",
)


def preparaciones_cocina():
    return PreparacionPedidoSector.objects.filter(
        sector__nombre__in=SECTORES_COCINA,
    ).select_related("sector", "pedido__cuenta__mesa").order_by("pedido_id", "pk")


def comprobar_grupo(preparaciones):
    primero = preparaciones[0]
    if any(
        any(getattr(preparacion, campo) != getattr(primero, campo) for campo in CAMPOS_TICKET)
        for preparacion in preparaciones[1:]
    ):
        raise TicketConflict("Los estados de la comanda de cocina son inconsistentes; requiere revisión.")
    return primero


def contenido_ticket(preparaciones):
    primero = preparaciones[0]
    pedido = primero.pedido
    productos = {sector: [] for sector in SECTORES_COCINA}
    for detalle in pedido.detalles.filter(
        sector_destino__nombre__in=SECTORES_COCINA,
    ).select_related("producto", "sector_destino").prefetch_related(
        "solicitudes_cancelacion",
    ).order_by("pk"):
        cantidad = cantidad_vigente(detalle)
        if cantidad > 0:
            productos[detalle.sector_destino.nombre].append({
                "detalle": detalle.pk,
                "producto": detalle.producto.nombre,
                "cantidad": cantidad,
            })
    return {
        "ticket": primero.pk,
        "pedido": pedido.pk,
        "cuenta": pedido.cuenta_id,
        "origen": pedido.cuenta.tipo,
        "identificacion": pedido.cuenta.identificacion,
        "sectores": [
            {"sector": sector, "productos": productos[sector]}
            for sector in SECTORES_COCINA if productos[sector]
        ],
    }


def consultar_tickets():
    resultado = []
    for _, grupo in groupby(preparaciones_cocina(), key=lambda prep: prep.pedido_id):
        preparaciones = list(grupo)
        primero = comprobar_grupo(preparaciones)
        if primero.estado_ticket == PreparacionPedidoSector.EstadoTicket.HISTORICO:
            continue
        resultado.append({
            "estado": primero.estado_ticket,
            "contenido": (
                primero.ticket_contenido
                if primero.ticket_contenido is not None
                and primero.estado_ticket != PreparacionPedidoSector.EstadoTicket.PENDIENTE
                else contenido_ticket(preparaciones)
            ),
            "intento": str(primero.ticket_intento) if primero.ticket_intento else None,
            "revision": primero.ticket_revision,
            "revisado_por": primero.ticket_revisado_por_id,
            "revisado_en": primero.ticket_revisado_en,
        })
    return resultado


def bloquear_sectores_cocina():
    # Espera también pedidos aún no confirmados del otro sector antes de elegir la cabeza.
    sectores = list(
        Sector.objects.select_for_update()
        .filter(nombre__in=SECTORES_COCINA).order_by("pk")
    )
    if {sector.nombre for sector in sectores} != set(SECTORES_COCINA):
        raise ValidationError("Los sectores PIZZA y PLATOS deben estar configurados.")


def guardar_grupo(preparaciones, **cambios):
    for preparacion in preparaciones:
        for campo, valor in cambios.items():
            setattr(preparacion, campo, valor)
        preparacion.save(update_fields=list(cambios))


def reservar_siguiente_ticket():
    if not transaction.get_autocommit():
        raise TicketConflict("El despacho de tickets debe iniciarse fuera de una transacción.")
    while True:
        candidato = (
            preparaciones_cocina().filter(estado_ticket__in=ESTADOS_EN_FILA)
            .values("pedido_id", "pedido__cuenta_id").first()
        )
        with transaction.atomic():
            if candidato is not None:
                Cuenta.objects.select_for_update().get(pk=candidato["pedido__cuenta_id"])
            bloquear_sectores_cocina()
            primero = (
                preparaciones_cocina().filter(estado_ticket__in=ESTADOS_EN_FILA)
                .values("pedido_id").first()
            )
            if primero is None:
                return None
            if candidato is None or primero["pedido_id"] != candidato["pedido_id"]:
                continue
            preparaciones = list(
                preparaciones_cocina().select_for_update(of=("self",))
                .filter(pedido_id=primero["pedido_id"])
            )
            cabeza = comprobar_grupo(preparaciones)
            if cabeza.estado_ticket != PreparacionPedidoSector.EstadoTicket.PENDIENTE:
                raise TicketConflict(
                    "La primera comanda está enviándose o tiene resultado incierto; requiere revisión."
                )
            if SolicitudCancelacionDetalle.objects.filter(
                detalle__pedido_id=cabeza.pedido_id,
                detalle__sector_destino__nombre__in=SECTORES_COCINA,
                estado=SolicitudCancelacionDetalle.Estado.PENDIENTE,
            ).exists():
                raise TicketConflict("La primera comanda tiene una cancelación pendiente de resolución.")
            contenido = contenido_ticket(preparaciones)
            if not contenido["sectores"]:
                guardar_grupo(
                    preparaciones, estado_ticket=PreparacionPedidoSector.EstadoTicket.OMITIDO,
                    ticket_revision="Sin productos vigentes al despachar.",
                )
                continue
            intento = uuid4()
            guardar_grupo(
                preparaciones, estado_ticket=PreparacionPedidoSector.EstadoTicket.ENVIANDO,
                ticket_intento=intento, ticket_contenido=contenido,
            )
            return {"contenido": contenido, "intento": intento}


def grupo_bloqueado(ticket_id):
    preparacion = PreparacionPedidoSector.objects.select_related("sector").get(pk=ticket_id)
    if preparacion.sector.nombre not in SECTORES_COCINA:
        raise ValidationError("El ticket no corresponde a cocina.")
    preparaciones = list(
        preparaciones_cocina().select_for_update(of=("self",)).filter(pedido_id=preparacion.pedido_id)
    )
    comprobar_grupo(preparaciones)
    return preparaciones


def registrar_resultado_ticket(ticket_id, intento, confirmado):
    if confirmado is not True and confirmado is not False:
        raise ValidationError("El resultado debe indicar confirmación o resultado incierto.")
    with transaction.atomic():
        preparaciones = grupo_bloqueado(ticket_id)
        cabeza = preparaciones[0]
        if (
            cabeza.ticket_intento != intento
            or cabeza.estado_ticket != PreparacionPedidoSector.EstadoTicket.ENVIANDO
        ):
            raise TicketConflict("El intento ya no está en curso; revisá su resultado.")
        estado = (
            PreparacionPedidoSector.EstadoTicket.IMPRESO if confirmado
            else PreparacionPedidoSector.EstadoTicket.INCIERTO
        )
        guardar_grupo(preparaciones, estado_ticket=estado)
        return estado


def imprimir_siguiente_ticket(imprimir):
    """El adaptador devuelve True solo ante confirmación de impresión; False es incierto."""
    reserva = reservar_siguiente_ticket()
    if reserva is None:
        return None
    ticket_id = reserva["contenido"]["ticket"]
    try:
        resultado = imprimir(reserva["contenido"], reserva["intento"])
        if resultado is not True and resultado is not False:
            raise ValueError("El mecanismo de impresión debe devolver True o False.")
    except Exception:
        registrar_resultado_ticket(ticket_id, reserva["intento"], False)
        raise
    estado = registrar_resultado_ticket(ticket_id, reserva["intento"], resultado)
    return {**reserva, "estado": estado}


def revisar_ticket(ticket_id, *, revisado_por, accion, observaciones):
    if not User.objects.filter(
        pk=revisado_por.pk, rol=User.Rol.BARRA, sector__nombre=Sector.Nombre.BARRA,
    ).exists():
        raise ValidationError("La revisión requiere un usuario de Barra del sector Barra.")
    if accion not in {"REINTENTAR", "NO_REIMPRIMIR"}:
        raise ValidationError("La acción debe ser REINTENTAR o NO_REIMPRIMIR.")
    if not isinstance(observaciones, str) or not observaciones.strip():
        raise ValidationError("Ingresá el resultado de la revisión física.")
    with transaction.atomic():
        preparaciones = grupo_bloqueado(ticket_id)
        cabeza = preparaciones[0]
        if cabeza.estado_ticket not in {
            PreparacionPedidoSector.EstadoTicket.ENVIANDO,
            PreparacionPedidoSector.EstadoTicket.INCIERTO,
        }:
            raise TicketConflict("Solo se pueden revisar intentos en curso o inciertos.")
        guardar_grupo(
            preparaciones,
            estado_ticket=(
                PreparacionPedidoSector.EstadoTicket.PENDIENTE if accion == "REINTENTAR"
                else PreparacionPedidoSector.EstadoTicket.OMITIDO
            ),
            ticket_revisado_por=revisado_por, ticket_revisado_en=timezone.now(),
            ticket_revision=observaciones.strip(),
        )
        return cabeza
