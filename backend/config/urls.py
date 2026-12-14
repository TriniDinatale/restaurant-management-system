from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from .views import (
    web_admin,
    web_barra,
    web_cancelaciones,
    web_home,
    web_mesas,
    web_pendiente,
)


def health_check(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("", web_home, name="web-home"),
    path("mesas/", web_mesas, name="web-mesas"),
    path("barra/preparacion/", web_barra, {"pagina": "preparacion"}, name="web-barra-preparacion"),
    path("barra/delivery/", web_barra, {"pagina": "delivery"}, name="web-barra-delivery"),
    path("barra/turnos/", web_barra, {"pagina": "turnos"}, name="web-barra-turnos"),
    path("barra/recaudacion/", web_barra, {"pagina": "recaudacion"}, name="web-barra-recaudacion"),
    path("pendiente/", web_pendiente, name="web-pendiente"),
    path("cancelaciones/", web_cancelaciones, name="web-cancelaciones"),
    path("panel-admin/", web_admin, name="web-admin"),
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health-check"),
    path("api/usuarios/", include("usuarios.urls")),
    path("api/productos/", include("productos.urls")),
    path("api/pedidos/", include("pedidos.urls")),
]