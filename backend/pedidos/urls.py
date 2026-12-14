
from django.urls import path

from .historial import (
    HistorialCierreDetailView,
    HistorialCierresListView,
    HistorialTurnoDetailView,
    HistorialTurnosListView,
)
from .views import (
    AbrirTurnoView,
    CierreRecaudacionMozoView,
    CierreGeneralView,
    TurnoActualView,
    PedidoCreateView,
    PedidoPorMesaCreateView,
    CuentaListCreateView,
    AvisosRetiroListView,
    ConfirmarRetiroView,
    ControlRetiroBarraListView,
    CobrarCuentaView,
    CobrarCuentaDeliveryView,
    CuentasDeliveryView,
    CuentaDeliveryDetalleView,
    PedidoDeliveryCreateView,
    CuentaConsumoView,
    MesaListView,
    BarraPedidoCreateView,
    AvisosCargaBarraListView,
    MarcarAvisoRetiroLeidoView,
    MarcarAvisosRetiroLeidosView,
    RegistroCargaBarraListView,
    PreparacionPedidoSectorEstadoView,
    PreparacionPedidoSectorListView,
    MarcarNotificacionesCancelacionLeidasView,
    ResolverSolicitudCancelacionView,
    NotificacionesCancelacionListView,
    SolicitudCancelacionCreateView,
    SolicitudesCancelacionPendientesView,
)
from .tickets_api import TicketsListView, TicketRevisionView

urlpatterns = [
    path(
        "",
        PedidoCreateView.as_view(),
        name="pedido-create",
    ),
    
    path("mesas/", MesaListView.as_view(), name="mesa-list"),
    path("delivery/cuentas/", CuentasDeliveryView.as_view(), name="delivery-cuentas"),
    path("delivery/cuentas/<int:pk>/", CuentaDeliveryDetalleView.as_view(), name="delivery-cuenta-detalle"),
    path("delivery/cuentas/<int:pk>/pedidos/", PedidoDeliveryCreateView.as_view(), name="delivery-pedido-create"),
    path("delivery/cuentas/<int:pk>/cobrar/", CobrarCuentaDeliveryView.as_view(), name="delivery-cuenta-cobrar"),
    path("tickets/", TicketsListView.as_view(), name="ticket-list"),
    path("tickets/<int:pk>/revision/", TicketRevisionView.as_view(), name="ticket-revision"),
    path("historial/turnos/", HistorialTurnosListView.as_view(), name="historial-turnos"),
    path("historial/turnos/<int:pk>/", HistorialTurnoDetailView.as_view(), name="historial-turno"),
    path("historial/cierres/", HistorialCierresListView.as_view(), name="historial-cierres"),
    path("historial/cierres/<int:pk>/", HistorialCierreDetailView.as_view(), name="historial-cierre"),
    path("turnos/", AbrirTurnoView.as_view(), name="turno-abrir"),
    path("turnos/actual/", TurnoActualView.as_view(), name="turno-actual"),
    path("turnos/<int:pk>/cierre/", CierreGeneralView.as_view(), name="turno-cierre-general"),
    path(
        "turnos/recaudacion/",
        CierreRecaudacionMozoView.as_view(),
        name="turno-recaudacion-mozo",
    ),
    path(
        "mesas/cargas/",
        PedidoPorMesaCreateView.as_view(),
        name="pedido-mesa-create",
    ),
    path(
        "barra/cargas/",
        BarraPedidoCreateView.as_view(),
        name="barra-carga-create",
    ),
    path(
        "barra/cargas/registro/",
        RegistroCargaBarraListView.as_view(),
        name="barra-carga-registro",
    ),
    path(
        "avisos/cargas/",
        AvisosCargaBarraListView.as_view(),
        name="aviso-carga-barra-list",
    ),
    path(
        "cuentas/",
        CuentaListCreateView.as_view(),
        name="cuenta-create",
    ),
    path(
        "cuentas/<int:pk>/consumo/",
        CuentaConsumoView.as_view(),
        name="cuenta-consumo",
    ),
    path(
        "cuentas/<int:pk>/cobrar/",
        CobrarCuentaView.as_view(),
        name="cuenta-cobrar",
    ),
    path(
        "cuentas/<int:cuenta_id>/detalles/<int:detalle_id>/cancelaciones/",
        SolicitudCancelacionCreateView.as_view(),
        name="detalle-solicitar-cancelacion",
    ),
    path(
        "cancelaciones/pendientes/",
        SolicitudesCancelacionPendientesView.as_view(),
        name="cancelacion-pendiente-list",
    ),
    path(
        "cancelaciones/notificaciones/",
        NotificacionesCancelacionListView.as_view(),
        name="cancelacion-notificacion-list",
    ),
    path(
        "cancelaciones/notificaciones/leidas/",
        MarcarNotificacionesCancelacionLeidasView.as_view(),
        name="cancelacion-notificacion-marcar-leidas",
    ),
    path(
        "cancelaciones/<int:pk>/resolver/",
        ResolverSolicitudCancelacionView.as_view(),
        name="cancelacion-resolver",
    ),
    path(
        "preparacion/",
        PreparacionPedidoSectorListView.as_view(),
        name="detalle-preparacion-list",
    ),
    path(
        "preparacion/<int:pk>/estado/",
        PreparacionPedidoSectorEstadoView.as_view(),
        name="detalle-preparacion-estado",
    ),
    path(
        "barra/retiros/",
        ControlRetiroBarraListView.as_view(),
        name="barra-retiros-list",
    ),
    path(
        "barra/retiros/<int:pk>/confirmar/",
        ConfirmarRetiroView.as_view(),
        name="barra-retiro-confirmar",
    ),
    path(
        "avisos/leidos/",
        MarcarAvisosRetiroLeidosView.as_view(),
        name="aviso-retiro-marcar-leidas",
    ),
    path(
        "avisos/<int:pk>/leido/",
        MarcarAvisoRetiroLeidoView.as_view(),
        name="aviso-retiro-marcar-leido",
    ),
    path(
        "avisos/",
        AvisosRetiroListView.as_view(),
        name="aviso-retiro-list",
    ),
]
