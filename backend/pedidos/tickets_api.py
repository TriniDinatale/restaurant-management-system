from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PreparacionPedidoSector
from .tickets import TicketConflict, consultar_tickets, revisar_ticket
from .views import IsBarraSector


class TicketAPIConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "ticket_conflict"


class TicketRevisionSerializer(serializers.Serializer):
    accion = serializers.ChoiceField(choices=["REINTENTAR", "NO_REIMPRIMIR"])
    observaciones = serializers.CharField(allow_blank=False, trim_whitespace=True)

    def validate(self, attrs):
        extras = set(self.initial_data) - set(self.fields)
        if extras:
            raise serializers.ValidationError({
                campo: "Este campo no puede ser enviado por el cliente."
                for campo in sorted(extras)
            })
        return attrs


class TicketsListView(APIView):
    permission_classes = [IsBarraSector]

    def get(self, request):
        if request.query_params:
            raise serializers.ValidationError("La consulta de cocina no admite filtros por sector.")
        try:
            return Response(consultar_tickets())
        except TicketConflict as exc:
            raise TicketAPIConflict(exc.messages[0]) from exc
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class TicketRevisionView(APIView):
    permission_classes = [IsBarraSector]

    def post(self, request, pk):
        serializer = TicketRevisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        get_object_or_404(PreparacionPedidoSector, pk=pk)
        try:
            preparacion = revisar_ticket(
                pk, revisado_por=request.user, **serializer.validated_data,
            )
        except TicketConflict as exc:
            raise TicketAPIConflict(exc.messages[0]) from exc
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return Response({
            "ticket": preparacion.pk,
            "estado": preparacion.estado_ticket,
            "revision": preparacion.ticket_revision,
            "revisado_por": preparacion.ticket_revisado_por_id,
            "revisado_en": preparacion.ticket_revisado_en,
        })
