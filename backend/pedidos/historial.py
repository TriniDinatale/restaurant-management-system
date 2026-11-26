from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import Count, Prefetch, Sum
from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination

from usuarios.permissions import IsAdministrador

from .models import (
    CierreRecaudacionMozo,
    CobroCuenta,
    ImporteCierreRecaudacionMozo,
    ImportePagoCuenta,
    Turno,
)


ZONA_RESTAURANTE = ZoneInfo("America/Argentina/Cordoba")
MEDIOS = CobroCuenta.Medio.values


def nombre_usuario(user):
    return user.get_full_name().strip() or user.username


class FiltrosHistorialSerializer(serializers.Serializer):
    desde = serializers.DateField(required=False)
    hasta = serializers.DateField(required=False)
    turno = serializers.IntegerField(min_value=1, required=False)
    tipo_turno = serializers.ChoiceField(choices=Turno.Tipo.choices, required=False)
    mozo = serializers.IntegerField(min_value=1, required=False)
    estado = serializers.ChoiceField(choices=Turno.Estado.choices, required=False)

    def validate(self, attrs):
        if attrs.get("hasta") and attrs["hasta"].year == 9999:
            raise serializers.ValidationError({"hasta": "La fecha está fuera del rango admitido."})
        if attrs.get("desde") and attrs.get("hasta") and attrs["desde"] > attrs["hasta"]:
            raise serializers.ValidationError({"hasta": "La fecha final debe ser posterior a la inicial."})
        return attrs


def filtrar_historial(request, queryset, campo_fecha, *, turnos=False):
    filtros = FiltrosHistorialSerializer(data=request.query_params)
    filtros.is_valid(raise_exception=True)
    datos = filtros.validated_data
    if "desde" in datos:
        inicio = datetime.combine(datos["desde"], time.min, tzinfo=ZONA_RESTAURANTE)
        queryset = queryset.filter(**{f"{campo_fecha}__gte": inicio})
    if "hasta" in datos:
        fin = datetime.combine(datos["hasta"] + timedelta(days=1), time.min, tzinfo=ZONA_RESTAURANTE)
        queryset = queryset.filter(**{f"{campo_fecha}__lt": fin})
    if "turno" in datos:
        queryset = queryset.filter(**{"pk" if turnos else "turno_id": datos["turno"]})
    if "tipo_turno" in datos:
        queryset = queryset.filter(**{
            "tipo_turno" if turnos else "turno__tipo_turno": datos["tipo_turno"]
        })
    if "estado" in datos:
        queryset = queryset.filter(**{"estado" if turnos else "turno__estado": datos["estado"]})
    if "mozo" in datos:
        queryset = queryset.filter(
            **{"cierres_recaudacion__mozo_id" if turnos else "mozo_id": datos["mozo"]}
        )
    return queryset


class PaginacionHistorial(PageNumberPagination):
    page_size = 20


class ImporteHistorialSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImporteCierreRecaudacionMozo
        fields = ["medio", "importe_esperado", "importe_declarado", "diferencia"]


class CierreHistorialSerializer(serializers.ModelSerializer):
    mozo_nombre = serializers.SerializerMethodField()
    confirmado_por_nombre = serializers.SerializerMethodField()
    turno_tipo = serializers.CharField(source="turno.tipo_turno", read_only=True)
    estado = serializers.SerializerMethodField()
    importes = ImporteHistorialSerializer(many=True, read_only=True)

    class Meta:
        model = CierreRecaudacionMozo
        fields = [
            "id", "turno_id", "turno_tipo", "mozo_id", "mozo_nombre",
            "confirmado_por_nombre", "fecha_confirmacion", "cantidad_cobros",
            "total_esperado", "total_declarado", "total_diferencia", "estado",
            "importes",
        ]

    def get_mozo_nombre(self, cierre):
        return nombre_usuario(cierre.mozo)

    def get_confirmado_por_nombre(self, cierre):
        return nombre_usuario(cierre.confirmado_por)

    def get_estado(self, cierre):
        return "CONFIRMADO"


def queryset_cierres():
    return CierreRecaudacionMozo.objects.select_related(
        "turno", "mozo", "confirmado_por",
    ).prefetch_related("importes")


def resumen_parcial(turno):
    esperados = dict.fromkeys(MEDIOS, Decimal("0.00"))
    declarados = dict.fromkeys(MEDIOS, Decimal("0.00"))
    for row in ImportePagoCuenta.objects.filter(cobro__turno=turno).values("medio").annotate(total=Sum("importe")):
        esperados[row["medio"]] = row["total"]
    for row in ImporteCierreRecaudacionMozo.objects.filter(cierre__turno=turno).values("medio").annotate(total=Sum("importe_declarado")):
        declarados[row["medio"]] = row["total"]
    return {
        "esperados": {medio: str(esperados[medio]) for medio in MEDIOS},
        "declarados": {medio: str(declarados[medio]) for medio in MEDIOS},
        "diferencias": {medio: str(declarados[medio] - esperados[medio]) for medio in MEDIOS},
    }


def presentar_recaudacion(turno):
    if turno.estado == Turno.Estado.ABIERTO:
        importes = resumen_parcial(turno)
    else:
        importes = turno.cierre_general
    if importes is None:
        return None
    campos = ("esperados", "declarados", "diferencias")
    resultado = {campo: {medio: importes[campo][medio] for medio in MEDIOS} for campo in campos}
    resultado["totales"] = {
        campo: str(sum((Decimal(resultado[campo][medio]) for medio in MEDIOS), Decimal("0.00")))
        for campo in campos
    }
    resultado["parcial"] = turno.estado == Turno.Estado.ABIERTO
    return resultado


class TurnoHistorialSerializer(serializers.ModelSerializer):
    abierto_por_nombre = serializers.SerializerMethodField()
    cerrado_por_nombre = serializers.SerializerMethodField()
    cantidad_cierres = serializers.IntegerField(read_only=True)
    recaudacion = serializers.SerializerMethodField()

    class Meta:
        model = Turno
        fields = [
            "id", "tipo_turno", "estado", "fecha_apertura", "fecha_cierre",
            "abierto_por_nombre", "cerrado_por_nombre", "importe_inicial_caja",
            "cantidad_cierres", "recaudacion",
        ]

    def get_abierto_por_nombre(self, turno):
        return nombre_usuario(turno.abierto_por)

    def get_cerrado_por_nombre(self, turno):
        return nombre_usuario(turno.cerrado_por) if turno.cerrado_por else None

    def get_recaudacion(self, turno):
        return presentar_recaudacion(turno)


class TurnoHistorialDetalleSerializer(TurnoHistorialSerializer):
    cierres = CierreHistorialSerializer(source="cierres_recaudacion", many=True, read_only=True)
    mozos_sin_cierre = serializers.SerializerMethodField()

    class Meta(TurnoHistorialSerializer.Meta):
        fields = TurnoHistorialSerializer.Meta.fields + ["cierres", "mozos_sin_cierre"]

    def get_mozos_sin_cierre(self, turno):
        rows = (
            CobroCuenta.objects.filter(turno=turno)
            .exclude(mozo_id__in=turno.cierres_recaudacion.values("mozo_id"))
            .values("mozo_id", "mozo__username", "mozo__first_name", "mozo__last_name")
            .annotate(cantidad_cobros=Count("id"))
            .order_by("mozo_id")
        )
        return [
            {
                "mozo_id": row["mozo_id"],
                "mozo_nombre": (
                    f'{row["mozo__first_name"]} {row["mozo__last_name"]}'.strip()
                    or row["mozo__username"]
                ),
                "cantidad_cobros": row["cantidad_cobros"],
            }
            for row in rows
        ]


def queryset_turnos():
    return Turno.objects.select_related("abierto_por", "cerrado_por").annotate(
        cantidad_cierres=Count("cierres_recaudacion"),
    )


class HistorialTurnosListView(generics.ListAPIView):
    permission_classes = [IsAdministrador]
    serializer_class = TurnoHistorialSerializer
    pagination_class = PaginacionHistorial

    def get_queryset(self):
        return filtrar_historial(
            self.request, queryset_turnos(), "fecha_apertura", turnos=True,
        ).order_by("-fecha_apertura", "-pk")


class HistorialTurnoDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAdministrador]
    serializer_class = TurnoHistorialDetalleSerializer

    def get_queryset(self):
        return queryset_turnos().prefetch_related(
            Prefetch("cierres_recaudacion", queryset=queryset_cierres()),
        )


class HistorialCierresListView(generics.ListAPIView):
    permission_classes = [IsAdministrador]
    serializer_class = CierreHistorialSerializer
    pagination_class = PaginacionHistorial

    def get_queryset(self):
        return filtrar_historial(
            self.request, queryset_cierres(), "fecha_confirmacion",
        ).order_by("-fecha_confirmacion", "-pk")


class HistorialCierreDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAdministrador]
    serializer_class = CierreHistorialSerializer
    queryset = queryset_cierres()
