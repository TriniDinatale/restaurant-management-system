
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q, Subquery, Sum, prefetch_related_objects
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.exceptions import APIException
from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.response import Response

from usuarios.models import Sector, User
from usuarios.permissions import IsAdministrador, IsBarra, IsMozo, IsPreparador

from .models import (
    AvisoCargaBarra,
    AvisoRetiro,
    CierreRecaudacionMozo,
    CobroCuenta,
    Cuenta,
    DetallePedido,
    ImportePagoCuenta,
    LecturaNotificacionCancelacion,
    Mesa,
    Pedido,
    PreparacionPedidoSector,
    SolicitudCancelacionDetalle,
    Turno,
)
from .serializers import (
    AvisoCargaBarraSerializer,
    AvisoRetiroSerializer,
    CierreRecaudacionMozoConsultaSerializer,
    CierreRecaudacionMozoResumenSerializer,
    ControlRetiroBarraSerializer,
    CuentaConsumoSerializer,
    CuentaDeliverySerializer,
    CobroCuentaCreateSerializer,
    CobroCuentaSerializer,
    CuentaSerializer,
    RegistroCargaBarraSerializer,
    MesaSerializer,
    PedidoSerializer,
    PedidoPorMesaSerializer,
    PedidoDeliveryInputSerializer,
    PedidoDeliverySerializer,
    DetallePedidoSerializer,
    crear_pedido_para_cuenta,
    PreparacionPedidoSectorSerializer,
    TransicionPreparacionSerializer,
    ResolverCancelacionSerializer,
    SolicitudCancelacionCreateSerializer,
    SolicitudCancelacionPendienteSerializer,
    SolicitudCancelacionNotificacionSerializer,
    SolicitudCancelacionSerializer,
    ConfirmarCierreRecaudacionMozoSerializer,
    ConfirmarCierreGeneralSerializer,
    TurnoAperturaSerializer,
    TurnoMozoSerializer,
    TurnoSerializer,
)
from .services import (
    CierreRecaudacionConflict,
    cantidad_disponible_cancelacion,
    confirmar_cierre_recaudacion_mozo,
    confirmar_cierre_general,
    detalles_vigentes_exist,
    detalles_vigentes_de_sector,
    estado_entrega,
    productos_pendientes_para_cierre,
    resumen_cierre_general,
    total_vigente_cuenta,
    turno_abierto_bloqueado,
    validar_mozo_sin_cierre,
)


class IsMozoOrBarra(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.rol in {User.Rol.MOZO, User.Rol.BARRA}
        )


class IsCancellationNotificationUser(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False
        if user.rol == User.Rol.MOZO:
            return True
        return (
            user.rol == User.Rol.BARRA
            and user.sector_id is not None
            and user.sector.nombre == Sector.Nombre.BARRA
        )


class IsCancellationReviewer(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.rol == User.Rol.BARRA
            and user.sector_id is not None
            and user.sector.nombre == Sector.Nombre.BARRA
        )


class IsBarraSector(BasePermission):
    message = "Solo un usuario de Barra del sector Barra puede realizar esta acción."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.rol == User.Rol.BARRA
            and user.sector_id is not None
            and user.sector.nombre == Sector.Nombre.BARRA
        )


class CanViewTurno(BasePermission):
    message = "No tenés permiso para consultar el turno."

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False
        if user.rol in {User.Rol.MOZO, User.Rol.ADMINISTRADOR}:
            return True
        return IsBarraSector().has_permission(request, view)


class IdempotencyKeyConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "La clave de idempotencia ya fue usada con otros datos."
    default_code = "idempotency_key_conflict"


class CuentaCobroConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "cuenta_cobro_conflict"


class TurnoAbiertoConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "Ya hay un turno abierto. Debe cerrarse antes de abrir uno nuevo."
    )
    default_code = "turno_abierto_conflict"


class CierreRecaudacionAPIConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "El cierre no se puede confirmar con el estado actual."
    default_code = "cierre_recaudacion_conflict"


class AbrirTurnoView(generics.GenericAPIView):
    """POST /api/pedidos/turnos/ — apertura manual del turno general."""

    permission_classes = [IsBarraSector]
    serializer_class = TurnoAperturaSerializer

    def respuesta_existente(self, datos):
        turno = (
            Turno.objects.select_related("abierto_por", "cerrado_por")
            .filter(clave_idempotencia=datos["clave_idempotencia"])
            .first()
        )
        if turno is None:
            return None
        if (
            turno.abierto_por_id != self.request.user.pk
            or turno.tipo_turno != datos["tipo_turno"]
            or turno.importe_inicial_caja != datos["importe_inicial_caja"]
        ):
            raise IdempotencyKeyConflict()
        return Response(TurnoSerializer(turno).data, status=status.HTTP_200_OK)

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        existente = self.respuesta_existente(datos)
        if existente is not None:
            return existente

        # La consulta previa solo da un mensaje claro; la garantía real es el
        # índice único parcial unique_turno_abierto.
        try:
            with transaction.atomic():
                if Turno.objects.filter(estado=Turno.Estado.ABIERTO).exists():
                    existente = self.respuesta_existente(datos)
                    if existente is not None:
                        return existente
                    raise TurnoAbiertoConflict()
                turno = Turno.objects.create(
                    tipo_turno=datos["tipo_turno"],
                    importe_inicial_caja=datos["importe_inicial_caja"],
                    clave_idempotencia=datos["clave_idempotencia"],
                    abierto_por=request.user,
                )
        except IntegrityError:
            existente = self.respuesta_existente(datos)
            if existente is not None:
                return existente
            if Turno.objects.filter(estado=Turno.Estado.ABIERTO).exists():
                raise TurnoAbiertoConflict()
            raise

        turno = Turno.objects.select_related("abierto_por", "cerrado_por").get(
            pk=turno.pk,
        )
        return Response(
            TurnoSerializer(turno).data,
            status=status.HTTP_201_CREATED,
        )


class TurnoActualView(generics.GenericAPIView):
    """GET /api/pedidos/turnos/actual/

    Siempre responde 200. Sin turno abierto: {"abierto": false, "turno": null}.
    Con turno abierto: {"abierto": true, "turno": {...}}. MOZO no recibe el
    importe inicial de caja.
    """

    permission_classes = [CanViewTurno]
    serializer_class = TurnoSerializer

    def get(self, request, *args, **kwargs):
        turno = (
            Turno.objects.select_related("abierto_por", "cerrado_por")
            .filter(estado=Turno.Estado.ABIERTO)
            .first()
        )
        if turno is None:
            return Response({"abierto": False, "turno": None})
        serializer_class = (
            TurnoMozoSerializer
            if request.user.rol == User.Rol.MOZO
            else TurnoSerializer
        )
        return Response(
            {"abierto": True, "turno": serializer_class(turno).data},
        )


class CierreGeneralView(generics.GenericAPIView):
    permission_classes = [IsBarraSector]
    serializer_class = ConfirmarCierreGeneralSerializer

    def get(self, request, pk):
        turno = get_object_or_404(Turno.objects.select_related("abierto_por"), pk=pk)
        try:
            resumen = (
                resumen_cierre_general(turno)
                if turno.estado == Turno.Estado.ABIERTO else None
            )
        except DjangoValidationError as exc:
            raise APIException(exc.messages[0]) from exc
        return Response({
            "turno": TurnoSerializer(turno).data,
            "resumen": resumen,
            "cierre": turno.cierre_general,
        })

    def post(self, request, pk):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            turno = confirmar_cierre_general(
                turno_id=pk, confirmado_por=request.user,
                revision=serializer.validated_data["revision"],
            )
        except Turno.DoesNotExist as exc:
            raise Http404 from exc
        except CierreRecaudacionConflict as exc:
            raise CierreRecaudacionAPIConflict(exc.messages[0]) from exc
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return Response({
            "turno": TurnoSerializer(turno).data,
            "resumen": None,
            "cierre": turno.cierre_general,
        })


class CierreRecaudacionMozoView(generics.GenericAPIView):
    permission_classes = [IsBarraSector]
    serializer_class = ConfirmarCierreRecaudacionMozoSerializer

    @staticmethod
    def cuentas_pendientes(mozo=None):
        cuentas = Cuenta.objects.filter(
            mozo_responsable__rol=User.Rol.MOZO,
        ).filter(
            Q(estado=Cuenta.Estado.ABIERTA) | Q(cobro__isnull=True),
        )
        if mozo is not None:
            cuentas = cuentas.filter(mozo_responsable=mozo)
        return cuentas

    def resumen_mozo(self, turno, mozo):
        cierre = (
            CierreRecaudacionMozo.objects.filter(turno=turno, mozo=mozo)
            .prefetch_related("importes")
            .first()
        )
        if cierre is not None:
            importes_por_medio = {
                importe.medio: importe for importe in cierre.importes.all()
            }
            if set(importes_por_medio) != set(CobroCuenta.Medio.values):
                raise APIException(
                    "El cierre confirmado no contiene los tres medios de pago."
                )
            importes = [
                {
                    "medio": medio,
                    "importe_esperado": importes_por_medio[medio].importe_esperado,
                    "importe_declarado": importes_por_medio[medio].importe_declarado,
                    "diferencia": importes_por_medio[medio].diferencia,
                }
                for medio in CobroCuenta.Medio.values
            ]
            cantidad_cobros = cierre.cantidad_cobros
            total_esperado = cierre.total_esperado
            total_declarado = cierre.total_declarado
            total_diferencia = cierre.total_diferencia
            cuentas_pendientes = 0
            estado_cierre = "CONFIRMADO"
            cierre_id = cierre.pk
            fecha_confirmacion = cierre.fecha_confirmacion
        else:
            cobros = CobroCuenta.objects.filter(turno=turno, mozo=mozo)
            importes_esperados = dict.fromkeys(
                CobroCuenta.Medio.values,
                Decimal("0.00"),
            )
            for item in (
                ImportePagoCuenta.objects.filter(cobro__in=cobros)
                .values("medio")
                .annotate(total=Sum("importe"))
            ):
                if item["medio"] not in importes_esperados:
                    raise APIException("Hay un cobro con un medio de pago inválido.")
                importes_esperados[item["medio"]] = item["total"]

            cantidad_cobros = cobros.count()
            total_esperado = sum(
                importes_esperados.values(),
                Decimal("0.00"),
            )
            total_declarado = None
            total_diferencia = None
            cuentas_pendientes = self.cuentas_pendientes(mozo).count()
            estado_cierre = (
                "BLOQUEADO"
                if cuentas_pendientes
                else "PENDIENTE"
                if cantidad_cobros
                else "NO_REQUIERE_CIERRE"
            )
            cierre_id = None
            fecha_confirmacion = None
            importes = [
                {
                    "medio": medio,
                    "importe_esperado": importes_esperados[medio],
                    "importe_declarado": None,
                    "diferencia": None,
                }
                for medio in CobroCuenta.Medio.values
            ]

        return CierreRecaudacionMozoResumenSerializer(
            {
                "mozo": {
                    "id": mozo.pk,
                    "nombre": mozo.get_full_name().strip() or mozo.username,
                },
                "cantidad_cobros": cantidad_cobros,
                "estado_cierre": estado_cierre,
                "requiere_cierre": cierre is None and cantidad_cobros > 0,
                "cuentas_pendientes": cuentas_pendientes,
                "tiene_cuentas_pendientes": cuentas_pendientes > 0,
                "cierre_id": cierre_id,
                "fecha_confirmacion": fecha_confirmacion,
                "importes": importes,
                "total_esperado": total_esperado,
                "total_declarado": total_declarado,
                "total_diferencia": total_diferencia,
            }
        ).data

    def turno_para_consulta(self, datos):
        turno = datos.get("turno_id")
        if turno is None:
            turno = Turno.objects.filter(estado=Turno.Estado.ABIERTO).first()
            if turno is None:
                raise CierreRecaudacionAPIConflict("No hay un turno abierto.")
            return turno

        mozo = datos["mozo_id"]
        if (
            turno.estado != Turno.Estado.ABIERTO
            and not CierreRecaudacionMozo.objects.filter(
                turno=turno,
                mozo=mozo,
            ).exists()
        ):
            raise Http404("No existe un cierre confirmado para ese mozo y turno.")
        return turno

    def get(self, request, *args, **kwargs):
        consulta = CierreRecaudacionMozoConsultaSerializer(
            data=request.query_params,
        )
        consulta.is_valid(raise_exception=True)
        datos = consulta.validated_data
        turno = self.turno_para_consulta(datos)
        turno_data = TurnoMozoSerializer(turno).data

        if "mozo_id" in datos:
            return Response(
                {
                    "turno": turno_data,
                    "mozo": self.resumen_mozo(turno, datos["mozo_id"]),
                }
            )

        mozo_ids = set(
            CobroCuenta.objects.filter(turno=turno).values_list(
                "mozo_id",
                flat=True,
            )
        )
        mozo_ids.update(
            CierreRecaudacionMozo.objects.filter(turno=turno).values_list(
                "mozo_id",
                flat=True,
            )
        )
        mozo_ids.update(
            self.cuentas_pendientes().values_list("mozo_responsable_id", flat=True)
        )
        mozos = User.objects.filter(
            pk__in=mozo_ids,
            rol=User.Rol.MOZO,
        ).order_by("last_name", "first_name", "username", "pk")
        return Response(
            {
                "turno": turno_data,
                "mozos": [
                    self.resumen_mozo(turno, mozo)
                    for mozo in mozos
                ],
            }
        )

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data
        try:
            cierre = confirmar_cierre_recaudacion_mozo(
                mozo=datos["mozo_id"],
                confirmado_por=request.user,
                clave_idempotencia=datos["clave_idempotencia"],
                importes_declarados=datos["importes_declarados"],
            )
        except CierreRecaudacionConflict as exc:
            raise CierreRecaudacionAPIConflict(exc.messages[0]) from exc
        except DjangoValidationError as exc:
            errores = (
                exc.message_dict
                if hasattr(exc, "message_dict")
                else exc.messages
            )
            raise serializers.ValidationError(errores) from exc

        cierre = (
            CierreRecaudacionMozo.objects.select_related("turno", "mozo")
            .prefetch_related("importes")
            .get(pk=cierre.pk)
        )
        return Response(
            {
                "turno": TurnoMozoSerializer(cierre.turno).data,
                "mozo": self.resumen_mozo(cierre.turno, cierre.mozo),
            },
            status=status.HTTP_200_OK,
        )


class PedidoCreateView(generics.CreateAPIView):
    serializer_class = PedidoSerializer
    permission_classes = [IsMozo]
    queryset = Pedido.objects.all()

class PedidoPorMesaCreateView(generics.CreateAPIView):
    serializer_class = PedidoPorMesaSerializer
    permission_classes = [IsMozo]
    queryset = Pedido.objects.all()


class MesaListView(generics.ListAPIView):
    serializer_class = MesaSerializer
    permission_classes = [IsMozoOrBarra]

    def get_queryset(self):
        pedidos_pendientes = (
            Pedido.objects.filter(
                mesa_id=OuterRef("pk"),
                cuenta__tipo=Cuenta.Tipo.SALON,
                cuenta__estado=Cuenta.Estado.ABIERTA,
            )
            .annotate(
                comida_vigente=detalles_vigentes_exist(
                    en_pedido="pk",
                    en_sector=None,
                    sectores={Sector.Nombre.PIZZA, Sector.Nombre.PLATOS},
                ),
            )
            .filter(comida_vigente=True)
            .exclude(avisos_retiro__origen=AvisoRetiro.Origen.COCINA)
            .order_by("fecha_creacion", "pk")
            .values("fecha_creacion")[:1]
        )
        return Mesa.objects.annotate(
            comida_pendiente_desde=Subquery(pedidos_pendientes),
        ).order_by("zona", "numero")


class CuentaListCreateView(generics.ListCreateAPIView):
    serializer_class = CuentaSerializer

    def get_queryset(self):
        return (
            Cuenta.objects.filter(estado=Cuenta.Estado.ABIERTA, tipo=Cuenta.Tipo.SALON)
            .select_related("mesa", "mozo_responsable")
        )

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsMozoOrBarra()]
        return [IsMozo()]


class CuentaConsumoView(generics.RetrieveAPIView):
    serializer_class = CuentaConsumoSerializer
    permission_classes = [IsMozoOrBarra]
    lookup_url_kwarg = "pk"

    def get_queryset(self):
        return (
            Cuenta.objects.filter(estado=Cuenta.Estado.ABIERTA, tipo=Cuenta.Tipo.SALON)
            .select_related("mesa", "mozo_responsable")
        )

    def get_object(self):
        cuenta = super().get_object()
        usuario = self.request.user
        if (
            usuario.rol == User.Rol.MOZO
            and cuenta.mozo_responsable_id != usuario.pk
        ):
            self.permission_denied(self.request)
        prefetch_related_objects(
            [cuenta],
            "pedidos__creado_por",
            "pedidos__mozo",
            "pedidos__aviso_carga_barra",
            "pedidos__detalles__producto",
            "pedidos__detalles__sector_destino",
            "pedidos__detalles__solicitudes_cancelacion__solicitante",
            "pedidos__detalles__solicitudes_cancelacion__resuelto_por",
            "pedidos__avisos_retiro",
        )
        return cuenta


class DeliveryNoDisponible(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "El usuario técnico de Delivery no está configurado correctamente."
    default_code = "delivery_no_disponible"


def usuario_tecnico_delivery():
    tecnico = User.objects.filter(
        es_delivery=True, rol=User.Rol.MOZO, is_active=False,
        is_staff=False, is_superuser=False, sector__nombre=Sector.Nombre.SALON,
    ).first()
    if tecnico is None or tecnico.has_usable_password():
        raise DeliveryNoDisponible()
    return tecnico


class CuentasDeliveryView(generics.ListCreateAPIView):
    permission_classes = [IsBarraSector]
    serializer_class = CuentaDeliverySerializer

    def get_queryset(self):
        return cuentas_delivery_abiertas()

    def post(self, request, *args, **kwargs):
        return registrar_pedido_delivery(request)


class CuentaDeliveryDetalleView(generics.RetrieveAPIView):
    permission_classes = [IsBarraSector]
    serializer_class = CuentaDeliverySerializer
    queryset = Cuenta.objects.none()

    def get_queryset(self):
        return cuentas_delivery_abiertas()


class PedidoDeliveryCreateView(generics.GenericAPIView):
    permission_classes = [IsBarraSector]
    serializer_class = PedidoDeliveryInputSerializer

    def post(self, request, *args, **kwargs):
        return registrar_pedido_delivery(request, cuenta_id=kwargs["pk"])


def cuentas_delivery_abiertas():
    return (
        Cuenta.objects.filter(tipo=Cuenta.Tipo.DELIVERY, estado=Cuenta.Estado.ABIERTA)
        .select_related("mozo_responsable")
        .prefetch_related(
            "pedidos__creado_por", "pedidos__mozo", "pedidos__aviso_carga_barra",
            "pedidos__detalles__producto", "pedidos__detalles__sector_destino",
            "pedidos__detalles__solicitudes_cancelacion__solicitante",
            "pedidos__detalles__solicitudes_cancelacion__resuelto_por",
            "pedidos__avisos_retiro",
        )
        .order_by("-fecha_apertura", "-pk")
    )


def registrar_pedido_delivery(request, *, cuenta_id=None):
    serializer = PedidoDeliveryInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    datos = serializer.validated_data

    def existente():
        pedido = (
            Pedido.objects.filter(clave_idempotencia_delivery=datos["clave_idempotencia"])
            .select_related("cuenta")
            .prefetch_related("detalles")
            .first()
        )
        if pedido is None:
            return None
        primer_pedido_id = (
            Pedido.objects.filter(cuenta_id=pedido.cuenta_id)
            .order_by("pk").values_list("pk", flat=True).first()
        )
        detalles = [
            {"producto": detalle.producto_id, "cantidad": detalle.cantidad}
            for detalle in sorted(pedido.detalles.all(), key=lambda item: item.pk)
        ]
        if (
            pedido.cuenta.tipo != Cuenta.Tipo.DELIVERY
            or pedido.creado_por_id != request.user.pk
            or (cuenta_id is None and pedido.pk != primer_pedido_id)
            or (cuenta_id is not None and (
                pedido.cuenta_id != cuenta_id or pedido.pk == primer_pedido_id
            ))
            or detalles != datos["detalles"]
        ):
            raise IdempotencyKeyConflict()
        return pedido

    pedido = existente()
    if pedido is not None:
        return Response(PedidoDeliverySerializer(pedido).data, status=status.HTTP_200_OK)

    with transaction.atomic():
        cuenta = None
        if cuenta_id is not None:
            cuenta = get_object_or_404(
                Cuenta.objects.select_for_update(of=("self",)),
                pk=cuenta_id, tipo=Cuenta.Tipo.DELIVERY, estado=Cuenta.Estado.ABIERTA,
            )
        turno = turno_abierto_bloqueado()
        pedido = existente()
        if pedido is not None:
            return Response(PedidoDeliverySerializer(pedido).data, status=status.HTTP_200_OK)
        if turno is None:
            raise CierreRecaudacionAPIConflict("No hay un turno abierto.")
        tecnico = usuario_tecnico_delivery()
        if cuenta is not None and cuenta.mozo_responsable_id != tecnico.pk:
            raise DeliveryNoDisponible()
        try:
            validar_mozo_sin_cierre(turno, tecnico.pk)
        except CierreRecaudacionConflict as exc:
            raise CierreRecaudacionAPIConflict(exc.messages[0]) from exc

        detalles = DetallePedidoSerializer(data=datos["detalles"], many=True)
        detalles.is_valid(raise_exception=True)
        if cuenta is None:
            cuenta = Cuenta.objects.create(
                tipo=Cuenta.Tipo.DELIVERY, mozo_responsable=tecnico,
            )
        pedido = crear_pedido_para_cuenta(
            cuenta, None, detalles.validated_data, request.user,
            clave_idempotencia_delivery=datos["clave_idempotencia"],
        )

    return Response(PedidoDeliverySerializer(pedido).data, status=status.HTTP_201_CREATED)


class CobrarCuentaView(generics.GenericAPIView):
    permission_classes = [IsMozo]
    serializer_class = CobroCuentaCreateSerializer

    def autorizar_cobro_existente(self, cobro):
        if cobro.mozo_id != self.request.user.pk:
            self.permission_denied(self.request)

    def bloquear_mesa(self, cuenta_id):
        mesa_id = (
            Cuenta.objects.filter(pk=cuenta_id)
            .values_list("mesa_id", flat=True)
            .first()
        )
        if mesa_id is None:
            raise Http404
        get_object_or_404(Mesa.objects.select_for_update(), pk=mesa_id)

    def obtener_cuenta_bloqueada(self, cuenta_id):
        return get_object_or_404(
            Cuenta.objects.select_for_update(of=("self",)).select_related(
                "mozo_responsable",
            ),
            pk=cuenta_id, estado=Cuenta.Estado.ABIERTA,
        )

    def responsable_cobro(self, cuenta):
        if cuenta.mozo_responsable_id is None:
            raise serializers.ValidationError(
                {
                    "cuenta": (
                        "La cuenta histórica no tiene responsable; "
                        "debe resolverse administrativamente antes del cobro."
                    )
                }
            )
        if cuenta.mozo_responsable_id != self.request.user.pk:
            self.permission_denied(self.request)
        return self.request.user

    def obtener_existente(self, datos):
        cobro = (
            CobroCuenta.objects.select_related("cuenta", "mozo")
            .prefetch_related("importes")
            .filter(clave_idempotencia=datos["clave_idempotencia"])
            .first()
        )
        if cobro is None:
            return None
        self.autorizar_cobro_existente(cobro)
        importes_guardados = {
            importe.medio: importe.importe for importe in cobro.importes.all()
        }
        importes_enviados = {
            item["medio"]: item["importe"] for item in datos["importes"]
        }
        if (
            cobro.cuenta_id != self.kwargs["pk"]
            or cobro.total_esperado != datos["total_esperado"]
            or importes_guardados != importes_enviados
        ):
            raise IdempotencyKeyConflict()
        return Response(
            CobroCuentaSerializer(cobro).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        existente = self.obtener_existente(datos)
        if existente is not None:
            return existente

        try:
            with transaction.atomic():
                self.bloquear_mesa(kwargs["pk"])
                existente = self.obtener_existente(datos)
                if existente is not None:
                    return existente
                cuenta = self.obtener_cuenta_bloqueada(kwargs["pk"])
                responsable = self.responsable_cobro(cuenta)

                existente = self.obtener_existente(datos)
                if existente is not None:
                    return existente
                if cuenta.estado != Cuenta.Estado.ABIERTA:
                    raise Http404

                if SolicitudCancelacionDetalle.objects.filter(
                    detalle__pedido__cuenta=cuenta,
                    estado=SolicitudCancelacionDetalle.Estado.PENDIENTE,
                ).exists():
                    raise CuentaCobroConflict(
                        "No se puede cerrar la cuenta mientras haya "
                        "solicitudes de cancelación pendientes."
                    )

                pendientes = productos_pendientes_para_cierre(cuenta)
                if pendientes:
                    raise CuentaCobroConflict(
                        "No se puede cobrar y cerrar la cuenta: todos los "
                        "productos vigentes deben estar listos y con retiro "
                        "habilitado por Barra. Pendientes: "
                        + "; ".join(pendientes[:5])
                        + ("; …" if len(pendientes) > 5 else ".")
                    )

                total_actual = total_vigente_cuenta(cuenta)
                if datos["total_esperado"] != total_actual:
                    raise CuentaCobroConflict(
                        "El total de la cuenta cambió. Revisá el nuevo total "
                        "antes de volver a cobrar."
                    )
                total_pagado = sum(
                    (item["importe"] for item in datos["importes"]),
                    start=Decimal("0.00"),
                )
                if total_pagado != total_actual:
                    raise serializers.ValidationError(
                        {
                            "importes": (
                                "La suma de los pagos debe coincidir exactamente "
                                "con el total vigente de la cuenta."
                            )
                        }
                    )

                # Orden de bloqueos: Mesa -> Cuenta -> Turno. El cierre general
                # deberá respetarlo (y bloquear sus cuentas/mesas antes que el turno).
                turno = turno_abierto_bloqueado()
                if turno is None:
                    raise CuentaCobroConflict(
                        "No hay un turno abierto. Solicitá a Barra que abra "
                        "el turno antes de cobrar."
                    )
                try:
                    validar_mozo_sin_cierre(turno, responsable.pk)
                except CierreRecaudacionConflict as exc:
                    raise CuentaCobroConflict(exc.messages[0]) from exc

                cobro = CobroCuenta.objects.create(
                    cuenta=cuenta,
                    mozo=responsable,
                    turno=turno,
                    total_cobrado=total_actual,
                    total_esperado=datos["total_esperado"],
                    clave_idempotencia=datos["clave_idempotencia"],
                )
                ImportePagoCuenta.objects.bulk_create(
                    [
                        ImportePagoCuenta(
                            cobro=cobro,
                            medio=item["medio"],
                            importe=item["importe"],
                        )
                        for item in datos["importes"]
                    ]
                )
                cuenta.cerrar()
                cobro = CobroCuenta.objects.select_related(
                    "cuenta",
                    "mozo",
                ).prefetch_related("importes").get(pk=cobro.pk)
                datos_respuesta = CobroCuentaSerializer(cobro).data
        except IntegrityError:
            existente = self.obtener_existente(datos)
            if existente is not None:
                return existente
            raise

        return Response(
            datos_respuesta,
            status=status.HTTP_201_CREATED,
        )


class CobrarCuentaDeliveryView(CobrarCuentaView):
    permission_classes = [IsBarraSector]

    def autorizar_cobro_existente(self, cobro):
        responsable = self.responsable_cobro(cobro.cuenta)
        if cobro.mozo_id != responsable.pk:
            raise DeliveryNoDisponible()

    def bloquear_mesa(self, cuenta_id):
        pass

    def obtener_cuenta_bloqueada(self, cuenta_id):
        return get_object_or_404(
            Cuenta.objects.select_for_update(of=("self",)).select_related("mozo_responsable"),
            pk=cuenta_id, tipo=Cuenta.Tipo.DELIVERY,
        )

    def responsable_cobro(self, cuenta):
        if cuenta.tipo != Cuenta.Tipo.DELIVERY:
            self.permission_denied(self.request)
        tecnico = usuario_tecnico_delivery()
        if cuenta.mozo_responsable_id != tecnico.pk:
            raise DeliveryNoDisponible()
        return tecnico


class SolicitudCancelacionCreateView(generics.GenericAPIView):
    permission_classes = [IsMozo]
    serializer_class = SolicitudCancelacionCreateSerializer

    def obtener_existente(self, datos):
        solicitud = (
            SolicitudCancelacionDetalle.objects.select_related(
                "solicitante",
                "detalle__pedido",
                "detalle__pedido__cuenta",
            )
            .filter(
                clave_idempotencia=datos["clave_idempotencia"],
            )
            .first()
        )
        if solicitud is None:
            return None

        mismo_pedido = (
            solicitud.solicitante_id == self.request.user.pk
            and solicitud.detalle.pedido.cuenta.mozo_responsable_id
            == self.request.user.pk
            and solicitud.detalle.pedido.cuenta_id
            == self.kwargs["cuenta_id"]
            and solicitud.detalle_id == self.kwargs["detalle_id"]
            and solicitud.cantidad == datos["cantidad"]
            and solicitud.motivo == datos["motivo"]
        )
        if not mismo_pedido:
            raise IdempotencyKeyConflict()
        return Response(
            SolicitudCancelacionSerializer(
                solicitud,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        existente = self.obtener_existente(datos)
        if existente is not None:
            return existente

        with transaction.atomic():
            mesa_id = (
                Cuenta.objects.filter(pk=kwargs["cuenta_id"])
                .values_list("mesa_id", flat=True)
                .first()
            )
            if mesa_id is None:
                raise Http404
            get_object_or_404(Mesa.objects.select_for_update(), pk=mesa_id)
            cuenta = get_object_or_404(
                Cuenta.objects.select_for_update(of=("self",)),
                pk=kwargs["cuenta_id"],
                estado=Cuenta.Estado.ABIERTA,
            )
            if cuenta.mozo_responsable_id != request.user.pk:
                self.permission_denied(request)

            pedido_id = (
                DetallePedido.objects.filter(
                    pk=kwargs["detalle_id"],
                    pedido__cuenta=cuenta,
                )
                .values_list("pedido_id", flat=True)
                .first()
            )
            if pedido_id is None:
                raise Http404
            pedido = get_object_or_404(
                Pedido.objects.select_for_update(of=("self",)),
                pk=pedido_id,
                cuenta=cuenta,
            )
            detalle = get_object_or_404(
                DetallePedido.objects.select_for_update(of=("self",))
                .select_related("pedido", "sector_destino"),
                pk=kwargs["detalle_id"],
                pedido=pedido,
            )
            existente = self.obtener_existente(datos)
            if existente is not None:
                return existente

            if estado_entrega(detalle) == "RETIRO_HABILITADO":
                raise serializers.ValidationError(
                    {
                        "detail": (
                            "No se pueden solicitar cancelaciones de "
                            "productos con retiro habilitado."
                        )
                    }
                )

            cantidad_disponible = cantidad_disponible_cancelacion(detalle)
            if serializer.validated_data["cantidad"] > cantidad_disponible:
                raise serializers.ValidationError(
                    {
                        "cantidad": (
                            "La cantidad supera las unidades disponibles "
                            "para cancelar."
                        )
                    }
                )
            try:
                with transaction.atomic():
                    solicitud = SolicitudCancelacionDetalle.objects.create(
                        detalle=detalle,
                        solicitante=request.user,
                        clave_idempotencia=datos["clave_idempotencia"],
                        cantidad=datos["cantidad"],
                        motivo=datos["motivo"],
                    )
            except IntegrityError:
                existente = self.obtener_existente(datos)
                if existente is not None:
                    return existente
                raise

        return Response(
            SolicitudCancelacionSerializer(
                solicitud,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )


class SolicitudesCancelacionPendientesView(generics.ListAPIView):
    permission_classes = [IsCancellationReviewer]
    serializer_class = SolicitudCancelacionPendienteSerializer

    def get_queryset(self):
        return (
            SolicitudCancelacionDetalle.objects.filter(
                estado=SolicitudCancelacionDetalle.Estado.PENDIENTE,
                detalle__pedido__cuenta__estado=Cuenta.Estado.ABIERTA,
            )
            .select_related(
                "solicitante",
                "detalle",
                "detalle__producto",
                "detalle__pedido",
                "detalle__pedido__cuenta",
                "detalle__pedido__mesa",
            )
            .prefetch_related(
                "detalle__solicitudes_cancelacion",
            )
            .order_by("fecha_solicitud", "pk")
        )


class NotificacionesCancelacionListView(generics.ListAPIView):
    permission_classes = [IsCancellationNotificationUser]
    serializer_class = SolicitudCancelacionNotificacionSerializer

    def get_queryset(self):
        leidas_por_usuario = LecturaNotificacionCancelacion.objects.filter(
            solicitud_id=OuterRef("pk"),
            usuario=self.request.user,
        )
        return _cancelaciones_visibles(self.request.user).annotate(
            leido=Exists(leidas_por_usuario),
        ).select_related(
            "solicitante",
            "resuelto_por",
            "detalle",
            "detalle__producto",
            "detalle__pedido",
            "detalle__pedido__cuenta",
            "detalle__pedido__mesa",
        ).prefetch_related(
            "detalle__solicitudes_cancelacion",
        ).order_by("-fecha_solicitud", "-pk")


def _cancelaciones_visibles(usuario):
    queryset = SolicitudCancelacionDetalle.objects.all()
    if usuario.rol == User.Rol.MOZO:
        return queryset.filter(solicitante=usuario)
    return queryset.filter(
        ~Q(estado=SolicitudCancelacionDetalle.Estado.PENDIENTE)
        | Q(
            estado=SolicitudCancelacionDetalle.Estado.PENDIENTE,
            detalle__pedido__cuenta__estado=Cuenta.Estado.ABIERTA,
        ),
    )


class MarcarNotificacionesCancelacionLeidasView(generics.GenericAPIView):
    permission_classes = [IsCancellationNotificationUser]

    def post(self, request, *args, **kwargs):
        solicitudes = list(
            _cancelaciones_visibles(request.user).values_list("pk", flat=True),
        )
        lecturas_existentes = set(
            LecturaNotificacionCancelacion.objects.filter(
                usuario=request.user,
                solicitud_id__in=solicitudes,
            ).values_list("solicitud_id", flat=True),
        )
        nuevas_lecturas = [
            LecturaNotificacionCancelacion(
                solicitud_id=solicitud_id,
                usuario=request.user,
            )
            for solicitud_id in solicitudes
            if solicitud_id not in lecturas_existentes
        ]
        LecturaNotificacionCancelacion.objects.bulk_create(
            nuevas_lecturas,
            ignore_conflicts=True,
        )
        return Response({"actualizadas": len(nuevas_lecturas)})


class ResolverSolicitudCancelacionView(generics.GenericAPIView):
    permission_classes = [IsCancellationReviewer]
    serializer_class = ResolverCancelacionSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        solicitud_id = kwargs["pk"]
        solicitud_referencia = get_object_or_404(
            SolicitudCancelacionDetalle.objects.select_related(
                "detalle__pedido__cuenta",
            ),
            pk=solicitud_id,
        )
        cuenta_id = solicitud_referencia.detalle.pedido.cuenta_id
        mesa_id = solicitud_referencia.detalle.pedido.cuenta.mesa_id

        with transaction.atomic():
            get_object_or_404(Mesa.objects.select_for_update(), pk=mesa_id)
            cuenta = get_object_or_404(
                Cuenta.objects.select_for_update(of=("self",)),
                pk=cuenta_id,
                estado=Cuenta.Estado.ABIERTA,
            )
            detalle_id = (
                SolicitudCancelacionDetalle.objects.filter(
                    pk=solicitud_id,
                    detalle__pedido__cuenta=cuenta,
                )
                .values_list("detalle_id", flat=True)
                .first()
            )
            if detalle_id is None:
                raise serializers.ValidationError(
                    {"detail": "La solicitud de cancelación no existe."},
                )
            pedido_id = DetallePedido.objects.filter(
                pk=detalle_id,
                pedido__cuenta=cuenta,
            ).values_list("pedido_id", flat=True).first()
            if pedido_id is None:
                raise serializers.ValidationError(
                    {"detail": "La solicitud de cancelación no existe."},
                )
            pedido = get_object_or_404(
                Pedido.objects.select_for_update(of=("self",)),
                pk=pedido_id,
                cuenta=cuenta,
            )
            detalle = get_object_or_404(
                DetallePedido.objects.select_for_update(of=("self",)),
                pk=detalle_id,
                pedido=pedido,
            )
            solicitud = get_object_or_404(
                SolicitudCancelacionDetalle.objects.select_for_update(
                    of=("self",),
                ).select_related(
                    "solicitante",
                    "resuelto_por",
                ),
                pk=solicitud_id,
                detalle=detalle,
                estado=SolicitudCancelacionDetalle.Estado.PENDIENTE,
            )
            if (
                serializer.validated_data["estado"]
                == SolicitudCancelacionDetalle.Estado.ACEPTADA
            ):
                cantidad_ya_cancelada = detalle.solicitudes_cancelacion.filter(
                    estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
                ).aggregate(total=Sum("cantidad"))["total"] or 0
                if cantidad_ya_cancelada + solicitud.cantidad > detalle.cantidad:
                    raise serializers.ValidationError(
                        {
                            "detail": (
                                "La cantidad solicitada ya no está disponible "
                                "para cancelar."
                            )
                        }
                    )
            solicitud.estado = serializer.validated_data["estado"]
            solicitud.resuelto_por = request.user
            solicitud.fecha_resolucion = timezone.now()
            solicitud.save(
                update_fields=[
                    "estado",
                    "resuelto_por",
                    "fecha_resolucion",
                ],
            )

        return Response(
            SolicitudCancelacionSerializer(
                solicitud,
                context=self.get_serializer_context(),
            ).data,
        )


class BarraPedidoCreateView(generics.CreateAPIView):
    serializer_class = PedidoSerializer
    permission_classes = [IsBarra]


class AvisosCargaBarraListView(generics.ListAPIView):
    serializer_class = AvisoCargaBarraSerializer
    permission_classes = [IsMozo]

    def get_queryset(self):
        return (
            AvisoCargaBarra.objects.filter(
                destinatario=self.request.user,
            )
            .select_related("pedido", "pedido__mesa")
            .prefetch_related(
                "pedido__detalles__producto",
                "pedido__detalles__sector_destino",
            )
        )


class RegistroCargaBarraListView(generics.ListAPIView):
    serializer_class = RegistroCargaBarraSerializer
    permission_classes = [IsAdministrador]

    def get_queryset(self):
        return (
            Pedido.objects.filter(aviso_carga_barra__isnull=False)
            .select_related(
                "creado_por",
                "cuenta",
                "cuenta__mozo_responsable",
                "mesa",
            )
            .prefetch_related(
                "detalles__producto",
                "detalles__sector_destino",
            )
        )


class PreparacionSectorMixin:
    permission_classes = [IsPreparador]

    def get_queryset(self):
        return (
            PreparacionPedidoSector.objects.filter(
                sector_id=self.request.user.sector_id,
            )
            .annotate(
                tiene_detalles_vigentes=detalles_vigentes_exist(),
            )
            .filter(tiene_detalles_vigentes=True)
            .select_related(
                "pedido",
                "pedido__mesa",
                "pedido__cuenta",
                "sector",
            )
            .prefetch_related(
                Prefetch(
                    "pedido__detalles",
                    queryset=DetallePedido.objects.select_related(
                        "producto",
                        "sector_destino",
                    ).prefetch_related(
                        "solicitudes_cancelacion",
                    ).order_by("pk"),
                ),
                "pedido__preparaciones_sectoriales__sector",
            )
            .order_by("pedido__fecha_creacion", "pk")
        )


class PreparacionPedidoSectorListView(
    PreparacionSectorMixin,
    generics.ListAPIView,
):
    serializer_class = PreparacionPedidoSectorSerializer


class PreparacionPedidoSectorEstadoView(
    PreparacionSectorMixin,
    generics.GenericAPIView,
):
    serializer_class = TransicionPreparacionSerializer

    def patch(self, request, *args, **kwargs):
        preparacion_autorizada = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            with transaction.atomic():
                cuenta = Cuenta.objects.select_for_update(of=("self",)).get(
                    pk=preparacion_autorizada.pedido.cuenta_id,
                )
                pedido = Pedido.objects.select_for_update(of=("self",)).get(
                    pk=preparacion_autorizada.pedido_id,
                    cuenta=cuenta,
                )
                preparacion = PreparacionPedidoSector.objects.select_for_update().select_related(
                    "sector",
                ).get(
                    pk=preparacion_autorizada.pk,
                    pedido=pedido,
                )
                if not detalles_vigentes_de_sector(
                    pedido,
                    preparacion.sector_id,
                    lock=True,
                ):
                    raise DjangoValidationError(
                        "La preparación no contiene productos vigentes."
                    )
                preparacion.transicionar_a(serializer.validated_data["estado"])

                if (
                    preparacion.sector.nombre == Sector.Nombre.BARRA
                    and preparacion.estado == PreparacionPedidoSector.Estado.LISTO
                ):
                    pedido.crear_aviso_retiro(
                        AvisoRetiro.Origen.BARRA,
                        request.user,
                    )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages,
            ) from exc

        prefetch_related_objects(
            [preparacion],
            "pedido__mesa",
            "pedido__detalles__producto",
            "pedido__detalles__sector_destino",
            "pedido__detalles__solicitudes_cancelacion",
            "pedido__preparaciones_sectoriales__sector",
        )
        return Response(
            PreparacionPedidoSectorSerializer(
                preparacion,
                context=self.get_serializer_context(),
            ).data,
        )


class ControlRetiroBarraListView(generics.ListAPIView):
    permission_classes = [IsBarra]
    serializer_class = ControlRetiroBarraSerializer

    def get_queryset(self):
        return (
            Pedido.objects.annotate(
                tiene_productos_cocina_vigentes=detalles_vigentes_exist(
                    en_pedido="pk",
                    en_sector=None,
                    sectores={
                        Sector.Nombre.PIZZA,
                        Sector.Nombre.PLATOS,
                    },
                ),
            )
            .filter(tiene_productos_cocina_vigentes=True)
            .exclude(
                avisos_retiro__origen=AvisoRetiro.Origen.COCINA,
            )
            .select_related("mesa", "mozo", "cuenta")
            .prefetch_related(
                Prefetch(
                    "detalles",
                    queryset=DetallePedido.objects.select_related(
                        "producto",
                        "sector_destino",
                    ).prefetch_related(
                        "solicitudes_cancelacion",
                    ).order_by("pk"),
                ),
                "preparaciones_sectoriales__sector",
            )
            .order_by("fecha_creacion", "pk")
        )


class ConfirmarRetiroView(generics.GenericAPIView):
    permission_classes = [IsBarra]
    serializer_class = ControlRetiroBarraSerializer

    def post(self, request, *args, **kwargs):
        try:
            with transaction.atomic():
                pedido_referencia = get_object_or_404(
                    Pedido.objects.select_related("cuenta"),
                    pk=kwargs["pk"],
                )
                Cuenta.objects.select_for_update(of=("self",)).get(
                    pk=pedido_referencia.cuenta_id,
                )
                pedido = get_object_or_404(
                    Pedido.objects.select_for_update(of=("self",)).select_related(
                        "mesa",
                        "mozo",
                    ),
                    pk=kwargs["pk"],
                )
                pedido.crear_aviso_retiro(
                    AvisoRetiro.Origen.COCINA,
                    request.user,
                )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages,
            ) from exc

        prefetch_related_objects(
            [pedido],
            "detalles__producto",
            "detalles__sector_destino",
            "detalles__solicitudes_cancelacion",
            "preparaciones_sectoriales__sector",
        )
        return Response(
            ControlRetiroBarraSerializer(
                pedido,
                context=self.get_serializer_context(),
            ).data,
        )


class AvisosRetiroListView(generics.ListAPIView):
    permission_classes = [IsMozo]
    serializer_class = AvisoRetiroSerializer

    def get_queryset(self):
        return AvisoRetiro.objects.filter(
            destinatario=self.request.user,
        ).select_related("pedido").order_by("-fecha_creacion", "-pk")


class MarcarAvisoRetiroLeidoView(generics.GenericAPIView):
    permission_classes = [IsMozo]

    def post(self, request, *args, **kwargs):
        aviso = get_object_or_404(
            AvisoRetiro.objects.filter(
                destinatario=request.user,
            ),
            pk=kwargs["pk"],
        )
        actualizados = AvisoRetiro.objects.filter(
            pk=aviso.pk,
            destinatario=request.user,
            leido_en__isnull=True,
        ).update(leido_en=timezone.now())
        return Response({"actualizados": actualizados})


class MarcarAvisosRetiroLeidosView(generics.GenericAPIView):
    permission_classes = [IsMozo]

    def post(self, request, *args, **kwargs):
        actualizados = AvisoRetiro.objects.filter(
            destinatario=request.user,
            leido_en__isnull=True,
        ).update(leido_en=timezone.now())
        return Response({"actualizados": actualizados})
