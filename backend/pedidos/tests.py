
from decimal import Decimal
from datetime import datetime, timedelta, timezone as datetime_timezone
from types import SimpleNamespace
from threading import Barrier, Event, Thread, current_thread
import time

from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, transaction
from django.db.models import ProtectedError
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, skipUnlessDBFeature
from django.test import TransactionTestCase as DjangoTransactionTestCase
from django.utils import timezone

from productos.models import Categoria, Producto
from usuarios.models import Sector, User

from .models import (
    AvisoRetiro,
    AvisoCargaBarra,
    CierreRecaudacionMozo,
    CobroCuenta,
    Cuenta,
    DetallePedido,
    ImporteCierreRecaudacionMozo,
    ImportePagoCuenta,
    LecturaNotificacionCancelacion,
    Mesa,
    Pedido,
    PreparacionPedidoSector,
    SolicitudCancelacionDetalle,
    Turno,
)
from .services import (
    CierreRecaudacionConflict,
    confirmar_cierre_general,
    confirmar_cierre_recaudacion_mozo,
    resumen_cierre_general,
)

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from unittest.mock import PropertyMock, patch
from django.db import DatabaseError, IntegrityError
from uuid import uuid4

TRIGGERS_SIN_TRUNCATE = (
    (
        "pedidos_cierrerecaudacionmozo",
        "pedidos_cierre_recaudacion_mozo_sin_truncate",
    ),
    (
        "pedidos_importecierrerecaudacionmozo",
        "pedidos_importe_cierre_recaudacion_mozo_sin_truncate",
    ),
)


class TransactionTestCase(DjangoTransactionTestCase):
    """El flush de Django usa TRUNCATE, que los triggers de cierres rechazan."""

    def _fixture_teardown(self):
        tablas = set(connection.introspection.table_names())
        activos = [(t, g) for t, g in TRIGGERS_SIN_TRUNCATE if t in tablas]
        with connection.cursor() as cursor:
            for tabla, trigger in activos:
                cursor.execute(f"ALTER TABLE {tabla} DISABLE TRIGGER {trigger}")
        try:
            super()._fixture_teardown()
        finally:
            with connection.cursor() as cursor:
                for tabla, trigger in activos:
                    cursor.execute(
                        f"ALTER TABLE {tabla} ENABLE TRIGGER {trigger}"
                    )


def preparar_pedido_para_cierre(pedido, estado=PreparacionPedidoSector.Estado.LISTO,
                                habilitar_retiro=True):
    """Deja la preparación de cada sector y el retiro como en el flujo real."""
    sectores = {}
    for detalle in pedido.detalles.select_related("sector_destino"):
        sectores[detalle.sector_destino_id] = detalle.sector_destino
    for sector in sectores.values():
        PreparacionPedidoSector.objects.update_or_create(
            pedido=pedido,
            sector=sector,
            defaults={"estado": estado},
        )
        if not habilitar_retiro:
            continue
        origen = (
            AvisoRetiro.Origen.BARRA
            if sector.nombre == Sector.Nombre.BARRA
            else AvisoRetiro.Origen.COCINA
        )
        AvisoRetiro.objects.get_or_create(
            pedido=pedido,
            origen=origen,
            defaults={
                "destinatario": pedido.mozo,
                "mensaje": f"{pedido.mesa.identificacion} — {origen}",
            },
        )


class MesaDemoraComidaTests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.platos = Sector.objects.create(nombre=Sector.Nombre.PLATOS)
        self.mozo = User.objects.create_user(
            username="mozo_plano", rol=User.Rol.MOZO, sector=self.salon,
        )
        self.operador = User.objects.create_user(
            username="barra_plano", rol=User.Rol.BARRA, sector=self.barra,
        )
        self.mesa = Mesa.objects.create(numero=1)
        self.cuenta = Cuenta.objects.create(mesa=self.mesa, mozo_responsable=self.mozo)
        categoria = Categoria.objects.create(nombre="Plano")
        self.productos = {
            sector.nombre: Producto.objects.create(
                nombre=sector.nombre, precio=Decimal("10.00"),
                categoria=categoria, sector_destino=sector,
            )
            for sector in (self.barra, self.pizza, self.platos)
        }
        self.client.force_authenticate(user=self.mozo)

    def crear_pedido(self, sectores, minutos):
        pedido = Pedido.objects.create(mesa=self.mesa, cuenta=self.cuenta, mozo=self.mozo)
        fecha = timezone.now() - timedelta(minutes=minutos)
        Pedido.objects.filter(pk=pedido.pk).update(fecha_creacion=fecha)
        for sector in sectores:
            DetallePedido.objects.create(
                pedido=pedido, producto=self.productos[sector], cantidad=2,
            )
        return pedido, fecha

    def fecha_plano(self):
        response = self.client.get(reverse("mesa-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return next(mesa for mesa in response.data if mesa["id"] == self.mesa.pk)[
            "comida_pendiente_desde"
        ]

    def test_sin_pedidos_o_solo_bebidas_no_hay_contador(self):
        self.assertIsNone(self.fecha_plano())
        self.crear_pedido([Sector.Nombre.BARRA], 30)
        self.assertIsNone(self.fecha_plano())

    def test_comida_pendiente_usa_fecha_mas_antigua_hasta_su_retiro(self):
        anterior, fecha_anterior = self.crear_pedido([Sector.Nombre.PIZZA, Sector.Nombre.PLATOS], 30)
        posterior, fecha_posterior = self.crear_pedido([Sector.Nombre.PLATOS], 10)
        AvisoRetiro.objects.create(
            pedido=anterior, origen=AvisoRetiro.Origen.BARRA, mensaje="Retiro",
        )
        self.assertEqual(datetime.fromisoformat(self.fecha_plano()), fecha_anterior)
        AvisoRetiro.objects.create(
            pedido=posterior, origen=AvisoRetiro.Origen.COCINA, mensaje="Retiro",
        )
        self.assertEqual(datetime.fromisoformat(self.fecha_plano()), fecha_anterior)
        AvisoRetiro.objects.filter(pedido=posterior).delete()
        AvisoRetiro.objects.create(
            pedido=anterior, origen=AvisoRetiro.Origen.COCINA, mensaje="Retiro",
        )
        self.assertEqual(datetime.fromisoformat(self.fecha_plano()), fecha_posterior)
        AvisoRetiro.objects.create(
            pedido=posterior, origen=AvisoRetiro.Origen.COCINA, mensaje="Retiro",
        )
        self.assertIsNone(self.fecha_plano())

    def test_cancelar_comida_antigua_conserva_demora_de_comida_mas_reciente(self):
        anterior, _ = self.crear_pedido([Sector.Nombre.PIZZA], 30)
        _, fecha_posterior = self.crear_pedido([Sector.Nombre.PLATOS], 10)
        SolicitudCancelacionDetalle.objects.create(
            detalle=anterior.detalles.get(), solicitante=self.mozo, cantidad=2,
            clave_idempotencia=uuid4(), motivo="Cancelacion",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        self.assertEqual(datetime.fromisoformat(self.fecha_plano()), fecha_posterior)

    def test_cancelacion_aceptada_total_se_excluye_pero_parcial_no(self):
        pedido, fecha = self.crear_pedido([Sector.Nombre.PIZZA], 20)
        detalle = pedido.detalles.get()
        SolicitudCancelacionDetalle.objects.create(
            detalle=detalle, solicitante=self.mozo, cantidad=1,
            clave_idempotencia=uuid4(), motivo="Cancelacion",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        self.assertEqual(datetime.fromisoformat(self.fecha_plano()), fecha)
        SolicitudCancelacionDetalle.objects.create(
            detalle=detalle, solicitante=self.mozo, cantidad=1,
            clave_idempotencia=uuid4(), motivo="Cancelacion",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        self.assertIsNone(self.fecha_plano())

    def test_cuenta_cerrada_no_aparece_y_consulta_no_crece_por_mesa(self):
        self.crear_pedido([Sector.Nombre.PIZZA], 20)
        self.cuenta.cerrar()
        Mesa.objects.create(numero=2)
        with self.assertNumQueries(1):
            self.assertIsNone(self.fecha_plano())
        self.client.force_authenticate(user=self.operador)
        self.assertIsNone(self.fecha_plano())


class PedidoModelTests(TestCase):
    def setUp(self):
        self.salon = Sector.objects.create(
            nombre=Sector.Nombre.SALON,
        )

        self.pizza = Sector.objects.create(
            nombre=Sector.Nombre.PIZZA,
        )

        self.mozo = User.objects.create_user(
            username="mozo_pedidos",
            password="test-password-123",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )

        self.cocina = User.objects.create_user(
            username="cocina_pedidos",
            password="test-password-123",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )

        self.mesa = Mesa.objects.create(numero=1)
        
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)
        
        self.categoria = Categoria.objects.create(
            nombre="Pizzas",
        )

        self.producto = Producto.objects.create(
            nombre="Pizza muzzarella",
            precio=Decimal("10000.00"),
            categoria=self.categoria,
            sector_destino=self.pizza,
        )

        self.pedido = Pedido.objects.create(
            mesa=self.mesa,
            mozo=self.mozo,
            cuenta=self.cuenta,
        )

    def test_mesa_number_is_unique_within_zone(self):
        mesa = Mesa(numero=1, zona=Mesa.Zona.SALON)

        with self.assertRaises(ValidationError):
            mesa.full_clean()

    def test_database_rejects_duplicate_number_in_same_zone(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Mesa.objects.bulk_create(
                    [Mesa(numero=1, zona=Mesa.Zona.SALON)]
                )

    def test_same_mesa_number_is_allowed_in_different_zones(self):
        salon = Mesa.objects.create(numero=2, zona=Mesa.Zona.SALON)
        vereda_a = Mesa.objects.create(numero=2, zona=Mesa.Zona.VEREDA_A)
        vereda_b = Mesa.objects.create(numero=2, zona=Mesa.Zona.VEREDA_B)

        self.assertEqual(
            {salon.numero, vereda_a.numero, vereda_b.numero},
            {2},
        )

    def test_mesa_identification_uses_zone_label_and_number(self):
        casos = [
            (Mesa.Zona.SALON, "Salón · Mesa 8"),
            (Mesa.Zona.VEREDA_A, "Vereda A · Mesa 3"),
            (Mesa.Zona.VEREDA_B, "Vereda B · Mesa 3"),
        ]

        for zona, identificacion in casos:
            with self.subTest(zona=zona):
                numero = 8 if zona == Mesa.Zona.SALON else 3
                mesa = Mesa(numero=numero, zona=zona)
                self.assertEqual(mesa.identificacion, identificacion)
                self.assertEqual(str(mesa), identificacion)

    def test_pedido_must_belong_to_mozo(self):
        pedido = Pedido(
            mesa=self.mesa,
            mozo=self.cocina,
            cuenta=self.cuenta,
        )

        with self.assertRaises(ValidationError):
            pedido.save()

    def test_pedido_can_belong_to_mozo(self):
        self.assertEqual(
            self.pedido.mozo,
            self.mozo,
        )

    def test_pedido_requires_account(self):
        pedido = Pedido(
            mesa=self.mesa,
            mozo=self.mozo,
        )

        with self.assertRaises(ValidationError):
            pedido.save()

    def test_detalle_copies_product_price(self):
        detalle = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=2,
        )

        self.assertEqual(
            detalle.precio_unitario,
            Decimal("10000.00"),
        )

    def test_detalle_copies_destination_sector(self):
        detalle = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=1,
        )

        self.assertEqual(
            detalle.sector_destino,
            self.pizza,
        )

    def test_product_price_change_does_not_modify_existing_detail(self):
        detalle = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=1,
        )

        self.producto.precio = Decimal("15000.00")
        self.producto.save()

        detalle.refresh_from_db()

        self.assertEqual(
            detalle.precio_unitario,
            Decimal("10000.00"),
        )

    def test_detalle_calculates_subtotal(self):
        detalle = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=3,
        )

        self.assertEqual(
            detalle.subtotal,
            Decimal("30000.00"),
        )

    def test_detalle_rejects_zero_quantity(self):
        detalle = DetallePedido(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=0,
        )

        with self.assertRaises(ValidationError):
            detalle.save()

    def test_detalle_rejects_inactive_product(self):
        self.producto.activo = False
        self.producto.save()

        detalle = DetallePedido(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=1,
        )

        with self.assertRaises(ValidationError):
            detalle.save()

    def test_detalle_rejects_product_from_inactive_category(self):
        self.categoria.activo = False
        self.categoria.save()

        detalle = DetallePedido(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=1,
        )

        with self.assertRaises(ValidationError):
            detalle.save()


class PedidoAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(
            nombre=Sector.Nombre.SALON,
        )

        self.barra = Sector.objects.create(
            nombre=Sector.Nombre.BARRA,
        )

        self.pizza = Sector.objects.create(
            nombre=Sector.Nombre.PIZZA,
        )

        self.mozo = User.objects.create_user(
            username="mozo_api",
            password="test-password-123",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )

        self.admin = User.objects.create_user(
            username="admin_api",
            password="test-password-123",
            rol=User.Rol.ADMINISTRADOR,
        )

        self.usuario_barra = User.objects.create_user(
            username="barra_api",
            password="test-password-123",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )

        self.cocina = User.objects.create_user(
            username="cocina_api",
            password="test-password-123",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )

        self.mesa = Mesa.objects.create(numero=1)
        
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)
        
        self.categoria = Categoria.objects.create(
            nombre="Pizzas",
        )

        self.producto = Producto.objects.create(
            nombre="Pizza muzzarella",
            precio=Decimal("10000.00"),
            categoria=self.categoria,
            sector_destino=self.pizza,
        )

        self.producto_barra = Producto.objects.create(
            nombre="Gaseosa",
            precio=Decimal("3000.00"),
            categoria=self.categoria,
            sector_destino=self.barra,
        )

        self.producto_platos = Producto.objects.create(
            nombre="Milanesa",
            precio=Decimal("8000.00"),
            categoria=self.categoria,
            sector_destino=Sector.objects.create(
                nombre=Sector.Nombre.PLATOS,
            ),
        )

        self.url = reverse("pedido-create")
        self.mesa_pedido_url = reverse("pedido-mesa-create")

        self.datos = {
            "mesa": self.mesa.pk,
            "cuenta": self.cuenta.pk,
            "detalles": [
                {
                    "producto": self.producto.pk,
                    "cantidad": 2,
                },
                {
                    "producto": self.producto_barra.pk,
                    "cantidad": 1,
                },
            ],
        }

    def enviar_por_mesa(self, mesa, mozo=None, producto=None):
        self.client.force_authenticate(user=mozo or self.mozo)
        return self.client.post(
            self.mesa_pedido_url,
            {
                "mesa": mesa.pk,
                "detalles": [
                    {
                        "producto": (producto or self.producto).pk,
                        "cantidad": 1,
                    },
                ],
            },
            format="json",
        )

    def test_first_table_order_opens_account_and_assigns_responsible(self):
        mesa = Mesa.objects.create(numero=31)

        response = self.enviar_por_mesa(mesa)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        cuenta = Cuenta.objects.get(mesa=mesa, estado=Cuenta.Estado.ABIERTA)
        pedido = Pedido.objects.get(mesa=mesa)
        self.assertEqual(pedido.cuenta, cuenta)
        self.assertEqual(cuenta.mozo_responsable, self.mozo)
        self.assertEqual(pedido.mozo, self.mozo)
        self.assertEqual(pedido.creado_por, self.mozo)

    def test_later_table_order_uses_same_open_account(self):
        mesa = Mesa.objects.create(numero=32)

        first = self.enviar_por_mesa(mesa)
        second = self.enviar_por_mesa(mesa)

        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)
        self.assertEqual(Cuenta.objects.filter(mesa=mesa).count(), 1)
        cuenta = Cuenta.objects.get(mesa=mesa)
        self.assertEqual(cuenta.pedidos.count(), 2)
        self.assertEqual(cuenta.mozo_responsable, self.mozo)

    def test_table_order_uses_account_opened_explicitly(self):
        mesa = Mesa.objects.create(numero=38)
        self.client.force_authenticate(user=self.mozo)
        opened = self.client.post(
            reverse("cuenta-create"),
            {"mesa": mesa.pk},
            format="json",
        )

        response = self.enviar_por_mesa(mesa)

        self.assertEqual(opened.status_code, status.HTTP_201_CREATED, opened.data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        cuenta = Cuenta.objects.get(mesa=mesa, estado=Cuenta.Estado.ABIERTA)
        pedido = Pedido.objects.get(mesa=mesa)
        self.assertEqual(Cuenta.objects.filter(mesa=mesa).count(), 1)
        self.assertEqual(pedido.cuenta_id, cuenta.pk)
        self.assertEqual(cuenta.mozo_responsable, self.mozo)

    def test_new_occupancy_uses_new_account_without_reusing_history(self):
        mesa = Mesa.objects.create(numero=33)
        first = self.enviar_por_mesa(mesa)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        first_pedido = Pedido.objects.get(mesa=mesa)
        first_cuenta = first_pedido.cuenta
        aviso_historico = AvisoRetiro.objects.create(
            pedido=first_pedido,
            destinatario=self.mozo,
            mensaje=mesa.identificacion,
        )
        aviso_carga_historico = AvisoCargaBarra.objects.create(
            pedido=first_pedido,
            destinatario=self.mozo,
        )
        first_cuenta.cerrar()

        otro_mozo = User.objects.create_user(
            username="nuevo_responsable_mesa",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        second = self.enviar_por_mesa(mesa, mozo=otro_mozo)

        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)
        second_pedido = Pedido.objects.exclude(pk=first_pedido.pk).get(mesa=mesa)
        second_cuenta = second_pedido.cuenta
        self.assertNotEqual(first_cuenta.pk, second_cuenta.pk)
        self.assertEqual(second_cuenta.mozo_responsable, otro_mozo)
        self.assertEqual(list(first_cuenta.pedidos.values_list("pk", flat=True)), [first_pedido.pk])
        self.assertEqual(list(second_cuenta.pedidos.values_list("pk", flat=True)), [second_pedido.pk])
        aviso_historico.refresh_from_db()
        self.assertEqual(aviso_historico.pedido, first_pedido)
        self.assertEqual(aviso_historico.destinatario, self.mozo)
        aviso_carga_historico.refresh_from_db()
        self.assertEqual(aviso_carga_historico.pedido, first_pedido)
        self.assertEqual(aviso_carga_historico.destinatario, self.mozo)

    def test_new_table_order_rolls_back_account_order_and_preparations_on_detail_failure(self):
        mesa = Mesa.objects.create(numero=34)
        self.client.force_authenticate(user=self.mozo)

        with patch(
            "pedidos.serializers.DetallePedido.objects.create",
            side_effect=RuntimeError("Fallo simulado al crear detalle."),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    self.mesa_pedido_url,
                    {
                        "mesa": mesa.pk,
                        "detalles": [
                            {"producto": self.producto.pk, "cantidad": 1},
                        ],
                    },
                    format="json",
                )

        self.assertFalse(Cuenta.objects.filter(mesa=mesa).exists())
        self.assertFalse(Pedido.objects.filter(mesa=mesa).exists())
        self.assertFalse(PreparacionPedidoSector.objects.filter(pedido__mesa=mesa).exists())

    def test_table_order_endpoint_is_exclusive_to_waiters(self):
        mesa = Mesa.objects.create(numero=35)
        for usuario in [self.admin, self.usuario_barra, self.cocina]:
            with self.subTest(rol=usuario.rol):
                response = self.enviar_por_mesa(mesa, mozo=usuario)
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.assertFalse(Cuenta.objects.filter(mesa=mesa).exists())
        self.assertFalse(Pedido.objects.filter(mesa=mesa).exists())

    def test_anonymous_user_cannot_use_table_order_endpoint(self):
        mesa = Mesa.objects.create(numero=37)

        response = self.client.post(
            self.mesa_pedido_url,
            {
                "mesa": mesa.pk,
                "detalles": [
                    {"producto": self.producto.pk, "cantidad": 1},
                ],
            },
            format="json",
        )

        self.assertIn(
            response.status_code,
            {
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            },
        )
        self.assertFalse(Cuenta.objects.filter(mesa=mesa).exists())
        self.assertFalse(Pedido.objects.filter(mesa=mesa).exists())

    def test_other_waiter_cannot_send_to_account_with_existing_responsible(self):
        mesa = Mesa.objects.create(numero=36)
        first = self.enviar_por_mesa(mesa)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        other = User.objects.create_user(
            username="otro_mozo_nueva_ruta",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )

        rejected = self.enviar_por_mesa(mesa, mozo=other)

        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("responsable", str(rejected.data).lower())
        cuenta = Cuenta.objects.get(mesa=mesa, estado=Cuenta.Estado.ABIERTA)
        self.assertEqual(cuenta.mozo_responsable, self.mozo)
        self.assertEqual(cuenta.pedidos.count(), 1)

    def test_anonymous_user_cannot_create_order(self):
        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertIn(
            response.status_code,
            {
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            },
        )

        self.assertEqual(Pedido.objects.count(), 0)

    def test_non_waiter_roles_cannot_create_order(self):
        for usuario in [
            self.admin,
            self.usuario_barra,
            self.cocina,
        ]:
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)

                response = self.client.post(
                    self.url,
                    self.datos,
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        self.assertEqual(Pedido.objects.count(), 0)

    def test_waiter_can_create_order_with_multiple_products(self):
        self.client.force_authenticate(user=self.mozo)

        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(DetallePedido.objects.count(), 2)

        pedido = Pedido.objects.get()
        self.cuenta.refresh_from_db()

        self.assertEqual(pedido.mozo, self.mozo)
        self.assertEqual(pedido.creado_por, self.mozo)
        self.assertEqual(self.cuenta.mozo_responsable, self.mozo)
        self.assertEqual(pedido.mesa, self.mesa)
        preparaciones = list(
            pedido.preparaciones_sectoriales.select_related("sector")
        )
        self.assertEqual(len(preparaciones), 2)
        self.assertEqual(
            {preparacion.sector.nombre for preparacion in preparaciones},
            {Sector.Nombre.PIZZA, Sector.Nombre.BARRA},
        )
        self.assertTrue(
            all(
                preparacion.estado
                == PreparacionPedidoSector.Estado.PENDIENTE
                for preparacion in preparaciones
            )
        )

    def test_multiple_details_in_one_sector_create_one_preparation(self):
        self.client.force_authenticate(user=self.mozo)
        response = self.client.post(
            self.url,
            {
                "mesa": self.mesa.pk,
                "cuenta": self.cuenta.pk,
                "detalles": [
                    {"producto": self.producto_barra.pk, "cantidad": 1},
                    {"producto": self.producto_barra.pk, "cantidad": 2},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        pedido = Pedido.objects.get()
        self.assertEqual(pedido.detalles.count(), 2)
        self.assertEqual(pedido.preparaciones_sectoriales.count(), 1)
        self.assertEqual(
            pedido.preparaciones_sectoriales.get().sector,
            self.barra,
        )

    def test_pizza_and_platos_create_independent_preparations(self):
        self.client.force_authenticate(user=self.mozo)
        response = self.client.post(
            self.url,
            {
                "mesa": self.mesa.pk,
                "cuenta": self.cuenta.pk,
                "detalles": [
                    {"producto": self.producto.pk, "cantidad": 1},
                    {"producto": self.producto_platos.pk, "cantidad": 1},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        pedido = Pedido.objects.get()
        self.assertEqual(pedido.preparaciones_sectoriales.count(), 2)
        self.assertEqual(
            set(
                pedido.preparaciones_sectoriales.values_list(
                    "sector__nombre",
                    flat=True,
                )
            ),
            {Sector.Nombre.PIZZA, Sector.Nombre.PLATOS},
        )
        self.assertFalse(pedido.cocina_lista)

    def test_order_copies_prices_and_destination_sectors(self):
        self.client.force_authenticate(user=self.mozo)

        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        detalle_pizza = DetallePedido.objects.get(
            producto=self.producto,
        )

        detalle_barra = DetallePedido.objects.get(
            producto=self.producto_barra,
        )

        self.assertEqual(
            detalle_pizza.precio_unitario,
            Decimal("10000.00"),
        )

        self.assertEqual(
            detalle_pizza.sector_destino,
            self.pizza,
        )

        self.assertEqual(
            detalle_barra.precio_unitario,
            Decimal("3000.00"),
        )

        self.assertEqual(
            detalle_barra.sector_destino,
            self.barra,
        )

    def test_order_requires_at_least_one_product(self):
        self.client.force_authenticate(user=self.mozo)

        response = self.client.post(
            self.url,
            {
                "mesa": self.mesa.pk,
                "detalles": [],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(Pedido.objects.count(), 0)

    def test_only_account_responsible_can_add_waiter_orders(self):
        self.client.force_authenticate(user=self.mozo)
        primera_respuesta = self.client.post(
            self.url,
            self.datos,
            format="json",
        )
        self.assertEqual(primera_respuesta.status_code, status.HTTP_201_CREATED)

        otro_mozo = User.objects.create_user(
            username="otro_mozo_api",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.client.force_authenticate(user=otro_mozo)
        respuesta_rechazada = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(
            respuesta_rechazada.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertIn("responsable", str(respuesta_rechazada.data).lower())
        self.assertEqual(Pedido.objects.count(), 1)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.mozo_responsable, self.mozo)

        self.client.force_authenticate(user=self.mozo)
        respuesta_responsable = self.client.post(
            self.url,
            self.datos,
            format="json",
        )
        self.assertEqual(
            respuesta_responsable.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(Pedido.objects.count(), 2)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.mozo_responsable, self.mozo)

    def test_legacy_account_with_orders_is_not_assigned_implicitly(self):
        Pedido.objects.create(
            mesa=self.mesa,
            cuenta=self.cuenta,
            mozo=self.mozo,
        )
        self.client.force_authenticate(user=self.mozo)

        response = self.client.post(self.url, self.datos, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("histórica", str(response.data).lower())
        self.cuenta.refresh_from_db()
        self.assertIsNone(self.cuenta.mozo_responsable_id)
        self.assertEqual(Pedido.objects.count(), 1)

    def test_order_requires_account(self):
        self.client.force_authenticate(user=self.mozo)
        datos = {**self.datos}
        datos.pop("cuenta")

        response = self.client.post(
            self.url,
            datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
            response.data,
        )
        self.assertEqual(Pedido.objects.count(), 0)

    def test_order_rejects_invalid_table(self):
        self.client.force_authenticate(user=self.mozo)

        datos = {
            **self.datos,
            "mesa": 999999,
        }

        response = self.client.post(
            self.url,
            datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(Pedido.objects.count(), 0)

    def test_order_rejects_inactive_product(self):
        self.client.force_authenticate(user=self.mozo)

        self.producto.activo = False
        self.producto.save()

        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(Pedido.objects.count(), 0)
        self.assertEqual(DetallePedido.objects.count(), 0)

    def test_order_rejects_zero_quantity(self):
        self.client.force_authenticate(user=self.mozo)

        datos = {
            "mesa": self.mesa.pk,
            "detalles": [
                {
                    "producto": self.producto.pk,
                    "cantidad": 0,
                },
            ],
        }

        response = self.client.post(
            self.url,
            datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(Pedido.objects.count(), 0)

    def test_client_cannot_override_price_or_destination(self):
        self.client.force_authenticate(user=self.mozo)

        datos = {
            "mesa": self.mesa.pk,
            "cuenta": self.cuenta.pk,
            "detalles": [
                {
                    "producto": self.producto.pk,
                    "cantidad": 1,
                    "precio_unitario": "1.00",
                    "sector_destino": self.barra.pk,
                },
            ],
        }

        response = self.client.post(
            self.url,
            datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        detalle = DetallePedido.objects.get()

        self.assertEqual(
            detalle.precio_unitario,
            Decimal("10000.00"),
        )

        self.assertEqual(
            detalle.sector_destino,
            self.pizza,
        )

    def test_client_cannot_assign_another_waiter(self):
        self.client.force_authenticate(user=self.mozo)

        datos = {
            **self.datos,
            "mozo": self.admin.pk,
        }

        response = self.client.post(
            self.url,
            datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        pedido = Pedido.objects.get()

        self.assertEqual(pedido.mozo, self.mozo)
    
    def test_order_is_rolled_back_if_second_detail_fails(self):
        self.client.force_authenticate(user=self.mozo)

        original_save = DetallePedido.save
        contador = 0

        def guardar_detalle(instancia, *args, **kwargs):
            nonlocal contador

            contador += 1

            if contador == 2:
                raise ValidationError(
                    "Error simulado al guardar el segundo detalle."
                )

            return original_save(instancia, *args, **kwargs)

        with patch.object(
            DetallePedido,
            "save",
            autospec=True,
            side_effect=guardar_detalle,
        ):
            with self.assertRaises(ValidationError):
                self.client.post(
                    self.url,
                    self.datos,
                    format="json",
                )

        self.assertEqual(contador, 2)

        self.assertEqual(
            Pedido.objects.count(),
            0,
        )
        self.cuenta.refresh_from_db()
        self.assertIsNone(self.cuenta.mozo_responsable_id)
        self.assertEqual(PreparacionPedidoSector.objects.count(), 0)

        self.assertEqual(
            DetallePedido.objects.count(),
            0,
        )
        self.assertEqual(PreparacionPedidoSector.objects.count(), 0)

    def test_order_rolls_back_if_preparation_creation_fails(self):
        self.client.force_authenticate(user=self.mozo)

        with patch(
            "pedidos.serializers.PreparacionPedidoSector.objects.bulk_create",
            side_effect=ValidationError("Error simulado al crear preparación."),
        ):
            with self.assertRaises(ValidationError):
                self.client.post(
                    self.url,
                    self.datos,
                    format="json",
                )

        self.assertEqual(Pedido.objects.count(), 0)
        self.assertEqual(DetallePedido.objects.count(), 0)
        self.assertEqual(PreparacionPedidoSector.objects.count(), 0)
    
    def test_order_rejects_closed_account(self):
        self.client.force_authenticate(user=self.mozo)

        self.cuenta.cerrar()

        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
            response.data,
        )
        self.assertEqual(Pedido.objects.count(), 0)
        self.assertEqual(DetallePedido.objects.count(), 0)

    def test_order_rejects_account_from_another_table(self):
        self.client.force_authenticate(user=self.mozo)

        otra_mesa = Mesa.objects.create(numero=2)

        datos = {
            **self.datos,
            "mesa": otra_mesa.pk,
        }

        response = self.client.post(
            self.url,
            datos,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
            response.data,
        )
        self.assertEqual(Pedido.objects.count(), 0)
        self.assertEqual(DetallePedido.objects.count(), 0)

        

class BarraCargaAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.mozo = User.objects.create_user(
            username="mozo_responsable",
            password="test-password",
            first_name="Ana",
            last_name="Gomez",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.otro_mozo = User.objects.create_user(
            username="otro_mozo_responsable",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.usuario_barra = User.objects.create_user(
            username="usuario_barra_cargas",
            password="test-password",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.admin = User.objects.create_user(
            username="admin_cargas",
            password="test-password",
            rol=User.Rol.ADMINISTRADOR,
        )
        self.cocina = User.objects.create_user(
            username="cocina_cargas",
            password="test-password",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )

        self.mesa = Mesa.objects.create(
            numero=1,
            zona=Mesa.Zona.VEREDA_B,
        )
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)
        self.categoria = Categoria.objects.create(nombre="Carga desde barra")
        self.bebida = Producto.objects.create(
            nombre="Limonada",
            precio=Decimal("2500.00"),
            categoria=self.categoria,
            sector_destino=self.barra,
        )
        self.comida = Producto.objects.create(
            nombre="Empanada",
            precio=Decimal("1800.00"),
            categoria=self.categoria,
            sector_destino=self.pizza,
        )
        self.pedido_url = reverse("pedido-create")
        self.carga_url = reverse("barra-carga-create")
        self.avisos_url = reverse("aviso-carga-barra-list")
        self.registro_url = reverse("barra-carga-registro")

    def crear_responsable(self, cuenta=None, mesa=None, mozo=None):
        cuenta = cuenta or self.cuenta
        mesa = mesa or cuenta.mesa
        self.client.force_authenticate(user=mozo or self.mozo)
        response = self.client.post(
            self.pedido_url,
            {
                "mesa": mesa.pk,
                "cuenta": cuenta.pk,
                "detalles": [
                    {"producto": self.comida.pk, "cantidad": 1},
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        cuenta.refresh_from_db()
        return response

    def cargar_desde_barra(self, cuenta=None, mesa=None, usuario=None):
        cuenta = cuenta or self.cuenta
        mesa = mesa or cuenta.mesa
        self.client.force_authenticate(user=usuario or self.usuario_barra)
        return self.client.post(
            self.carga_url,
            {
                "mesa": mesa.pk,
                "cuenta": cuenta.pk,
                "mozo": self.otro_mozo.pk,
                "creado_por": self.admin.pk,
                "detalles": [
                    {"producto": self.bebida.pk, "cantidad": 3},
                    {"producto": self.comida.pk, "cantidad": 2},
                ],
            },
            format="json",
        )

    def test_barra_load_uses_responsible_and_records_author_and_notice_details(self):
        self.crear_responsable()

        response = self.cargar_desde_barra()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        pedido_carga = Pedido.objects.get(creado_por=self.usuario_barra)
        self.cuenta.refresh_from_db()
        self.assertEqual(pedido_carga.mozo, self.mozo)
        self.assertEqual(pedido_carga.creado_por, self.usuario_barra)
        self.assertEqual(self.cuenta.mozo_responsable, self.mozo)
        self.assertEqual(
            list(
                pedido_carga.detalles.order_by("producto__nombre").values_list(
                    "producto__nombre",
                    "cantidad",
                    "precio_unitario",
                    "sector_destino__nombre",
                )
            ),
            [
                ("Empanada", 2, Decimal("1800.00"), Sector.Nombre.PIZZA),
                ("Limonada", 3, Decimal("2500.00"), Sector.Nombre.BARRA),
            ],
        )
        self.assertEqual(
            set(pedido_carga.preparaciones_sectoriales.values_list(
                "sector__nombre",
                flat=True,
            )),
            {Sector.Nombre.BARRA, Sector.Nombre.PIZZA},
        )

        aviso = AvisoCargaBarra.objects.get(pedido=pedido_carga)
        self.assertEqual(aviso.destinatario, self.mozo)
        self.client.force_authenticate(user=self.mozo)
        avisos = self.client.get(self.avisos_url)
        self.assertEqual(avisos.status_code, status.HTTP_200_OK)
        self.assertEqual(len(avisos.data), 1)
        self.assertEqual(avisos.data[0]["pedido"], pedido_carga.pk)
        self.assertEqual(
            avisos.data[0]["mesa_identificacion"],
            "Vereda B · Mesa 1",
        )
        self.assertEqual(
            {
                (detalle["producto_nombre"], detalle["cantidad"])
                for detalle in avisos.data[0]["detalles"]
            },
            {("Limonada", 3), ("Empanada", 2)},
        )

    def test_barra_cannot_assign_responsible_to_empty_account(self):
        response = self.cargar_desde_barra()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("responsable", str(response.data).lower())
        self.cuenta.refresh_from_db()
        self.assertIsNone(self.cuenta.mozo_responsable_id)
        self.assertFalse(Pedido.objects.exists())
        self.assertFalse(AvisoCargaBarra.objects.exists())

    def test_barra_load_endpoint_is_exclusive_to_barra(self):
        for usuario in [self.mozo, self.admin, self.cocina]:
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)
                response = self.client.post(
                    self.carga_url,
                    {
                        "mesa": self.mesa.pk,
                        "cuenta": self.cuenta.pk,
                        "detalles": [
                            {"producto": self.bebida.pk, "cantidad": 1},
                        ],
                    },
                    format="json",
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

    def test_barra_notice_list_isolated_to_authenticated_waiter(self):
        self.crear_responsable()
        primera_carga = self.cargar_desde_barra()
        self.assertEqual(primera_carga.status_code, status.HTTP_201_CREATED)

        otra_mesa = Mesa.objects.create(numero=1, zona=Mesa.Zona.SALON)
        otra_cuenta = Cuenta.objects.create(mesa=otra_mesa)
        self.crear_responsable(
            cuenta=otra_cuenta,
            mesa=otra_mesa,
            mozo=self.otro_mozo,
        )
        segunda_carga = self.cargar_desde_barra(
            cuenta=otra_cuenta,
            mesa=otra_mesa,
        )
        self.assertEqual(segunda_carga.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.mozo)
        avisos_mozo = self.client.get(
            self.avisos_url,
            {"destinatario": self.otro_mozo.pk},
        )
        self.assertEqual(len(avisos_mozo.data), 1)
        self.assertEqual(
            avisos_mozo.data[0]["mesa_identificacion"],
            "Vereda B · Mesa 1",
        )

        self.client.force_authenticate(user=self.otro_mozo)
        avisos_otro_mozo = self.client.get(self.avisos_url)
        self.assertEqual(len(avisos_otro_mozo.data), 1)
        self.assertEqual(
            avisos_otro_mozo.data[0]["mesa_identificacion"],
            "Salón · Mesa 1",
        )

        self.client.force_authenticate(user=self.usuario_barra)
        self.assertEqual(
            self.client.get(self.avisos_url).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_administrator_can_consult_barra_load_registry(self):
        self.crear_responsable()
        response = self.cargar_desde_barra()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        pedido_carga = Pedido.objects.get(creado_por=self.usuario_barra)

        self.client.force_authenticate(user=self.admin)
        registro = self.client.get(self.registro_url)

        self.assertEqual(registro.status_code, status.HTTP_200_OK)
        self.assertEqual(len(registro.data), 1)
        carga = registro.data[0]
        self.assertEqual(carga["id"], pedido_carga.pk)
        self.assertEqual(carga["autor_id"], self.usuario_barra.pk)
        self.assertEqual(carga["autor_nombre"], self.usuario_barra.username)
        self.assertEqual(carga["cuenta"], self.cuenta.pk)
        self.assertEqual(carga["mesa_identificacion"], "Vereda B · Mesa 1")
        self.assertEqual(carga["responsable_id"], self.mozo.pk)
        self.assertEqual(carga["responsable_nombre"], "Ana Gomez")
        self.assertTrue(carga["fecha_creacion"])
        self.assertEqual(len(carga["detalles"]), 2)

        User.objects.filter(pk=self.usuario_barra.pk).update(
            rol=User.Rol.ADMINISTRADOR,
        )
        self.usuario_barra.refresh_from_db()
        self.assertEqual(self.usuario_barra.rol, User.Rol.ADMINISTRADOR)
        self.client.force_authenticate(user=self.admin)
        registro_tras_cambio_rol = self.client.get(self.registro_url)
        self.assertEqual(registro_tras_cambio_rol.status_code, status.HTTP_200_OK)
        self.assertEqual(len(registro_tras_cambio_rol.data), 1)
        self.assertEqual(registro_tras_cambio_rol.data[0]["id"], pedido_carga.pk)
        User.objects.filter(pk=self.usuario_barra.pk).update(
            rol=User.Rol.BARRA,
        )
        self.usuario_barra.refresh_from_db()

        self.client.force_authenticate(user=self.mozo)
        self.assertEqual(
            self.client.get(self.registro_url).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=self.usuario_barra)
        self.assertEqual(
            self.client.get(self.registro_url).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_barra_notice_failure_rolls_back_order_and_details(self):
        self.crear_responsable()
        conteo_pedidos = Pedido.objects.count()
        conteo_detalles = DetallePedido.objects.count()
        conteo_preparaciones = PreparacionPedidoSector.objects.count()

        with patch.object(
            AvisoCargaBarra,
            "save",
            side_effect=RuntimeError("fallo al crear aviso"),
        ):
            with self.assertRaises(RuntimeError):
                self.cargar_desde_barra()

        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.mozo_responsable, self.mozo)
        self.assertEqual(Pedido.objects.count(), conteo_pedidos)
        self.assertEqual(DetallePedido.objects.count(), conteo_detalles)
        self.assertEqual(
            PreparacionPedidoSector.objects.count(),
            conteo_preparaciones,
        )
        self.assertFalse(AvisoCargaBarra.objects.exists())


class CuentaModelTests(TestCase):
    def setUp(self):
        self.mesa = Mesa.objects.create(numero=10)

    def test_new_account_starts_open(self):
        cuenta = Cuenta.objects.create(mesa=self.mesa)

        self.assertEqual(
            cuenta.estado,
            Cuenta.Estado.ABIERTA,
        )
        self.assertIsNotNone(cuenta.fecha_apertura)
        self.assertIsNone(cuenta.fecha_cierre)

    def test_same_table_cannot_have_two_open_accounts(self):
        Cuenta.objects.create(mesa=self.mesa)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Cuenta.objects.create(mesa=self.mesa)

        self.assertEqual(
            Cuenta.objects.filter(
                mesa=self.mesa,
                estado=Cuenta.Estado.ABIERTA,
            ).count(),
            1,
        )

    def test_closing_account_records_closing_date(self):
        cuenta = Cuenta.objects.create(mesa=self.mesa)

        cuenta.cerrar()
        cuenta.refresh_from_db()

        self.assertEqual(
            cuenta.estado,
            Cuenta.Estado.CERRADA,
        )
        self.assertIsNotNone(cuenta.fecha_cierre)

    def test_closed_account_cannot_be_closed_again(self):
        cuenta = Cuenta.objects.create(mesa=self.mesa)
        cuenta.cerrar()

        with self.assertRaises(ValidationError):
            cuenta.cerrar()

    def test_table_can_be_reopened_after_closing(self):
        primera_cuenta = Cuenta.objects.create(
            mesa=self.mesa,
        )
        primera_cuenta.cerrar()

        segunda_cuenta = Cuenta.objects.create(
            mesa=self.mesa,
        )

        self.assertNotEqual(
            primera_cuenta.pk,
            segunda_cuenta.pk,
        )

        self.assertEqual(
            primera_cuenta.estado,
            Cuenta.Estado.CERRADA,
        )

        self.assertEqual(
            segunda_cuenta.estado,
            Cuenta.Estado.ABIERTA,
        )

        self.assertEqual(
            self.mesa.cuentas.count(),
            2,
        )

    def test_different_tables_can_have_open_accounts(self):
        otra_mesa = Mesa.objects.create(numero=11)

        Cuenta.objects.create(mesa=self.mesa)
        Cuenta.objects.create(mesa=otra_mesa)

        self.assertEqual(
            Cuenta.objects.filter(
                estado=Cuenta.Estado.ABIERTA,
            ).count(),
            2,
        )


class CuentaAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(
            nombre=Sector.Nombre.SALON,
        )
        self.barra = Sector.objects.create(
            nombre=Sector.Nombre.BARRA,
        )
        self.pizza = Sector.objects.create(
            nombre=Sector.Nombre.PIZZA,
        )

        self.mozo = User.objects.create_user(
            username="mozo_cuenta_api",
            password="test-password-123",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.admin = User.objects.create_user(
            username="admin_cuenta_api",
            password="test-password-123",
            rol=User.Rol.ADMINISTRADOR,
        )
        self.usuario_barra = User.objects.create_user(
            username="barra_cuenta_api",
            password="test-password-123",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.cocina = User.objects.create_user(
            username="cocina_cuenta_api",
            password="test-password-123",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )

        self.mesa = Mesa.objects.create(numero=20)
        self.url = reverse("cuenta-create")
        self.mesas_url = reverse("mesa-list")
        self.datos = {"mesa": self.mesa.pk}

    def test_waiter_can_open_account(self):
        self.client.force_authenticate(user=self.mozo)

        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Cuenta.objects.count(), 1)
        self.assertEqual(Cuenta.objects.get().mesa, self.mesa)
        self.assertIsNone(Cuenta.objects.get().mozo_responsable_id)

    def test_non_waiter_roles_cannot_open_account(self):
        for usuario in [self.admin, self.usuario_barra, self.cocina]:
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)

                response = self.client.post(
                    self.url,
                    self.datos,
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        self.assertEqual(Cuenta.objects.count(), 0)

    def test_anonymous_user_cannot_open_account(self):
        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertIn(
            response.status_code,
            {
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            },
        )
        self.assertEqual(Cuenta.objects.count(), 0)

    def test_open_account_cannot_be_duplicated_for_same_table(self):
        self.client.force_authenticate(user=self.mozo)

        primera_respuesta = self.client.post(
            self.url,
            self.datos,
            format="json",
        )
        segunda_respuesta = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(
            primera_respuesta.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            segunda_respuesta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertIn("mesa", segunda_respuesta.data)
        self.assertEqual(Cuenta.objects.count(), 1)

    def test_new_account_is_open(self):
        self.client.force_authenticate(user=self.mozo)

        response = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["estado"], Cuenta.Estado.ABIERTA)

    def test_open_accounts_list_includes_table_identification_only(self):
        self.client.force_authenticate(user=self.mozo)
        segunda_mesa = Mesa.objects.create(
            numero=21,
            zona=Mesa.Zona.VEREDA_A,
        )
        cuenta_abierta = Cuenta.objects.create(mesa=segunda_mesa)
        cuenta_abierta.mozo_responsable = self.mozo
        cuenta_abierta.save(update_fields=["mozo_responsable"])
        cuenta_cerrada = Cuenta.objects.create(mesa=self.mesa)
        cuenta_cerrada.cerrar()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [cuenta["id"] for cuenta in response.data],
            [cuenta_abierta.pk],
        )
        self.assertEqual(
            response.data[0]["mesa_identificacion"],
            "Vereda A · Mesa 21",
        )
        self.assertEqual(response.data[0]["mesa"], segunda_mesa.pk)
        self.assertEqual(
            response.data[0]["mozo_responsable_id"],
            self.mozo.pk,
        )
        self.assertEqual(
            response.data[0]["mozo_responsable_nombre"],
            self.mozo.username,
        )
        self.mozo.first_name = "Ana"
        self.mozo.last_name = "Gomez"
        self.mozo.save(update_fields=["first_name", "last_name"])
        response_con_nombre = self.client.get(self.url)
        self.assertEqual(
            response_con_nombre.data[0]["mozo_responsable_nombre"],
            "Ana Gomez",
        )

    def test_mesa_list_returns_identification_ordered_by_zone_and_number(self):
        self.client.force_authenticate(user=self.mozo)
        salon_3 = Mesa.objects.create(numero=3, zona=Mesa.Zona.SALON)
        vereda_a_3 = Mesa.objects.create(numero=3, zona=Mesa.Zona.VEREDA_A)
        vereda_b_3 = Mesa.objects.create(numero=3, zona=Mesa.Zona.VEREDA_B)

        response = self.client.get(self.mesas_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [(mesa["zona"], mesa["numero"]) for mesa in response.data],
            [
                (Mesa.Zona.SALON, 3),
                (Mesa.Zona.SALON, 20),
                (Mesa.Zona.VEREDA_A, 3),
                (Mesa.Zona.VEREDA_B, 3),
            ],
        )
        self.assertEqual(
            [mesa["identificacion"] for mesa in response.data],
            [
                "Salón · Mesa 3",
                "Salón · Mesa 20",
                "Vereda A · Mesa 3",
                "Vereda B · Mesa 3",
            ],
        )
        self.assertEqual(
            [mesa["id"] for mesa in response.data],
            [salon_3.pk, self.mesa.pk, vereda_a_3.pk, vereda_b_3.pk],
        )

    def test_mesa_and_account_get_lists_allow_mozo_and_barra(self):
        for usuario in [self.mozo, self.usuario_barra]:
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)
                self.assertEqual(
                    self.client.get(self.mesas_url).status_code,
                    status.HTTP_200_OK,
                )
                self.assertEqual(
                    self.client.get(self.url).status_code,
                    status.HTTP_200_OK,
                )

    def test_account_post_remains_mozo_only_when_barra_can_get_lists(self):
        self.client.force_authenticate(user=self.usuario_barra)
        self.assertEqual(
            self.client.get(self.mesas_url).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(self.url).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(self.url, self.datos, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(user=self.admin)
        for url in [self.mesas_url, self.url]:
            with self.subTest(url=url):
                self.assertEqual(
                    self.client.get(url).status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        self.client.force_authenticate(user=None)
        for url in [self.mesas_url, self.url]:
            with self.subTest(url=url):
                self.assertIn(
                    self.client.get(url).status_code,
                    {
                        status.HTTP_401_UNAUTHORIZED,
                        status.HTTP_403_FORBIDDEN,
                    },
                )

    def test_account_can_be_reopened_after_closing(self):
        self.client.force_authenticate(user=self.mozo)

        primera_respuesta = self.client.post(
            self.url,
            self.datos,
            format="json",
        )
        primera_cuenta = Cuenta.objects.get(pk=primera_respuesta.data["id"])
        primera_cuenta.cerrar()

        segunda_respuesta = self.client.post(
            self.url,
            self.datos,
            format="json",
        )

        self.assertEqual(
            segunda_respuesta.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(Cuenta.objects.count(), 2)
        self.assertEqual(
            Cuenta.objects.filter(
                mesa=self.mesa,
                estado=Cuenta.Estado.ABIERTA,
            ).count(),
            1,
        )

    def test_unique_constraint_collision_returns_validation_error(self):
        self.client.force_authenticate(user=self.mozo)
        driver_error = Exception("duplicate key")
        driver_error.diag = SimpleNamespace(
            constraint_name="unique_cuenta_abierta_por_mesa",
        )
        integrity_error = IntegrityError("duplicate key")
        integrity_error.__cause__ = driver_error

        with patch(
            "pedidos.serializers.Cuenta.objects.create",
            side_effect=integrity_error,
        ):
            response = self.client.post(
                self.url,
                self.datos,
                format="json",
            )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertIn("mesa", response.data)
        self.assertEqual(Cuenta.objects.count(), 0)


class PreparacionPedidoSectorAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.platos = Sector.objects.create(nombre=Sector.Nombre.PLATOS)

        self.mozo = User.objects.create_user(
            username="mozo_preparacion",
            password="test-password-123",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.usuario_barra = User.objects.create_user(
            username="barra_preparacion",
            password="test-password-123",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.cocina_pizza = User.objects.create_user(
            username="cocina_pizza_preparacion",
            password="test-password-123",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )
        self.cocina_platos = User.objects.create_user(
            username="cocina_platos_preparacion",
            password="test-password-123",
            rol=User.Rol.COCINA,
            sector=self.platos,
        )
        self.admin = User.objects.create_user(
            username="admin_preparacion",
            password="test-password-123",
            rol=User.Rol.ADMINISTRADOR,
        )

        self.mesa = Mesa.objects.create(numero=30)
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)
        self.pedido = Pedido.objects.create(
            mesa=self.mesa,
            mozo=self.mozo,
            cuenta=self.cuenta,
        )
        self.categoria = Categoria.objects.create(
            nombre="Preparacion",
        )

        self.detalles = {}
        for nombre, sector, cantidad in [
            ("Bebida preparacion", self.barra, 2),
            ("Pizza preparacion", self.pizza, 2),
            ("Plato preparacion", self.platos, 2),
        ]:
            self.detalles[sector.nombre] = []
            for indice in range(cantidad):
                producto = Producto.objects.create(
                    nombre=f"{nombre} {indice}",
                    precio=Decimal("1000.00"),
                    categoria=self.categoria,
                    sector_destino=sector,
                )
                self.detalles[sector.nombre].append(
                    DetallePedido.objects.create(
                        pedido=self.pedido,
                        producto=producto,
                        cantidad=1,
                    )
                )

        self.preparaciones = {
            sector.nombre: PreparacionPedidoSector.objects.create(
                pedido=self.pedido,
                sector=sector,
            )
            for sector in [self.barra, self.pizza, self.platos]
        }

        self.list_url = reverse("detalle-preparacion-list")

    def estado_url(self, preparacion):
        return reverse(
            "detalle-preparacion-estado",
            args=[preparacion.pk],
        )

    def preparaciones_visibles(self, response):
        return {preparacion["sector"]: preparacion for preparacion in response.data}

    def test_new_preparations_start_pending_and_are_unique_per_sector(self):
        self.assertEqual(PreparacionPedidoSector.objects.count(), 3)
        for preparacion in self.preparaciones.values():
            with self.subTest(sector=preparacion.sector.nombre):
                self.assertEqual(
                    preparacion.estado,
                    PreparacionPedidoSector.Estado.PENDIENTE,
                )

    def test_barra_only_sees_bar_preparation_and_products(self):
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        visible = self.preparaciones_visibles(response)
        self.assertEqual(set(visible), {Sector.Nombre.BARRA})
        self.assertEqual(
            len(visible[Sector.Nombre.BARRA]["detalles"]),
            2,
        )
        self.assertEqual(visible[Sector.Nombre.BARRA]["mesa"], self.mesa.numero)
        self.assertEqual(visible[Sector.Nombre.BARRA]["zona"], self.mesa.zona)
        self.assertEqual(
            visible[Sector.Nombre.BARRA]["identificacion"],
            self.mesa.identificacion,
        )
        self.assertEqual(
            [
                (detalle["producto_nombre"], detalle["cantidad"])
                for detalle in visible[Sector.Nombre.BARRA]["detalles"]
            ],
            [
                (detalle.producto.nombre, detalle.cantidad)
                for detalle in self.detalles[Sector.Nombre.BARRA]
            ],
        )
        self.assertEqual(visible[Sector.Nombre.BARRA]["coordinacion_cocina"], [])

    def test_pizza_kitchen_sees_only_pizza_products_and_platos_status(self):
        self.client.force_authenticate(user=self.cocina_pizza)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        visible = self.preparaciones_visibles(response)
        self.assertEqual(set(visible), {Sector.Nombre.PIZZA})
        self.assertEqual(len(visible[Sector.Nombre.PIZZA]["detalles"]), 2)
        self.assertEqual(
            visible[Sector.Nombre.PIZZA]["coordinacion_cocina"],
            [{"sector": Sector.Nombre.PLATOS, "estado": "PENDIENTE"}],
        )

    def test_platos_kitchen_sees_only_platos_products_and_pizza_status(self):
        self.client.force_authenticate(user=self.cocina_platos)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        visible = self.preparaciones_visibles(response)
        self.assertEqual(set(visible), {Sector.Nombre.PLATOS})
        self.assertEqual(len(visible[Sector.Nombre.PLATOS]["detalles"]), 2)
        self.assertEqual(
            visible[Sector.Nombre.PLATOS]["coordinacion_cocina"],
            [{"sector": Sector.Nombre.PIZZA, "estado": "PENDIENTE"}],
        )

    def test_single_sector_orders_have_no_cooking_coordination(self):
        PreparacionPedidoSector.objects.filter(
            pedido=self.pedido,
            sector__nombre=Sector.Nombre.PLATOS,
        ).delete()

        self.client.force_authenticate(user=self.cocina_pizza)
        pizza_response = self.client.get(self.list_url)
        self.assertEqual(
            self.preparaciones_visibles(pizza_response)[Sector.Nombre.PIZZA][
                "coordinacion_cocina"
            ],
            [],
        )

        self.client.force_authenticate(user=self.cocina_platos)
        platos_response = self.client.get(self.list_url)
        self.assertEqual(platos_response.data, [])

    def test_client_sector_parameter_does_not_change_visible_preparations(self):
        self.client.force_authenticate(user=self.cocina_pizza)

        response = self.client.get(
            self.list_url,
            {"sector": Sector.Nombre.PLATOS},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            set(self.preparaciones_visibles(response)),
            {Sector.Nombre.PIZZA},
        )

    def test_barra_can_advance_its_preparation_to_ready(self):
        preparacion = self.preparaciones[Sector.Nombre.BARRA]
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.patch(
            self.estado_url(preparacion),
            {"estado": PreparacionPedidoSector.Estado.LISTO},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(
            response.data["estado"],
            PreparacionPedidoSector.Estado.LISTO,
        )
        self.assertEqual(
            AvisoRetiro.objects.filter(
                pedido=self.pedido,
                origen=AvisoRetiro.Origen.BARRA,
            ).count(),
            1,
        )
        repeated = self.client.patch(
            self.estado_url(preparacion),
            {"estado": PreparacionPedidoSector.Estado.LISTO},
            format="json",
        )
        self.assertEqual(repeated.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AvisoRetiro.objects.filter(
                pedido=self.pedido,
                origen=AvisoRetiro.Origen.BARRA,
            ).count(),
            1,
        )

    def test_barra_can_finish_legacy_in_preparation_state(self):
        preparacion = self.preparaciones[Sector.Nombre.BARRA]
        self.client.force_authenticate(user=self.usuario_barra)
        started = self.client.patch(
            self.estado_url(preparacion),
            {"estado": PreparacionPedidoSector.Estado.EN_PREPARACION},
            format="json",
        )
        self.assertEqual(started.status_code, status.HTTP_200_OK)
        ready = self.client.patch(
            self.estado_url(preparacion),
            {"estado": PreparacionPedidoSector.Estado.LISTO},
            format="json",
        )
        self.assertEqual(ready.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AvisoRetiro.objects.filter(
                pedido=self.pedido,
                origen=AvisoRetiro.Origen.BARRA,
            ).count(),
            1,
        )

    def test_cocina_cannot_skip_directly_to_listo(self):
        preparacion = self.preparaciones[Sector.Nombre.PIZZA]
        self.client.force_authenticate(user=self.cocina_pizza)

        response = self.client.patch(
            self.estado_url(preparacion),
            {"estado": PreparacionPedidoSector.Estado.LISTO},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        preparacion.refresh_from_db()
        self.assertEqual(
            preparacion.estado,
            PreparacionPedidoSector.Estado.PENDIENTE,
        )

    def test_kitchen_can_advance_only_its_sector_preparation(self):
        for usuario, nombre_sector in [
            (self.cocina_pizza, Sector.Nombre.PIZZA),
            (self.cocina_platos, Sector.Nombre.PLATOS),
        ]:
            with self.subTest(sector=nombre_sector):
                preparacion = self.preparaciones[nombre_sector]
                self.client.force_authenticate(user=usuario)

                response = self.client.patch(
                    self.estado_url(preparacion),
                    {"estado": PreparacionPedidoSector.Estado.EN_PREPARACION},
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_200_OK)

                response = self.client.patch(
                    self.estado_url(preparacion),
                    {"estado": PreparacionPedidoSector.Estado.LISTO},
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(
                    response.data["estado"],
                    PreparacionPedidoSector.Estado.LISTO,
                )

    def test_workers_cannot_transition_preparation_from_another_sector(self):
        for usuario, otro_sector in [
            (self.usuario_barra, Sector.Nombre.PIZZA),
            (self.usuario_barra, Sector.Nombre.PLATOS),
            (self.cocina_pizza, Sector.Nombre.PLATOS),
            (self.cocina_platos, Sector.Nombre.PIZZA),
        ]:
            with self.subTest(usuario=usuario.username, sector=otro_sector):
                preparacion = self.preparaciones[otro_sector]
                self.client.force_authenticate(user=usuario)

                response = self.client.patch(
                    self.estado_url(preparacion),
                    {"estado": PreparacionPedidoSector.Estado.EN_PREPARACION},
                    format="json",
                )

                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
                preparacion.refresh_from_db()
                self.assertEqual(
                    preparacion.estado,
                    PreparacionPedidoSector.Estado.PENDIENTE,
                )

    def test_mozo_and_admin_cannot_access_preparation(self):
        for usuario in [self.mozo, self.admin]:
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)

                list_response = self.client.get(self.list_url)
                transition_response = self.client.patch(
                    self.estado_url(self.preparaciones[Sector.Nombre.BARRA]),
                    {"estado": PreparacionPedidoSector.Estado.EN_PREPARACION},
                    format="json",
                )

                self.assertEqual(
                    list_response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )
                self.assertEqual(
                    transition_response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

    def test_anonymous_user_cannot_access_preparation(self):
        responses = [
            self.client.get(self.list_url),
            self.client.patch(
                self.estado_url(self.preparaciones[Sector.Nombre.BARRA]),
                {"estado": PreparacionPedidoSector.Estado.EN_PREPARACION},
                format="json",
            ),
        ]

        for response in responses:
            self.assertIn(
                response.status_code,
                {
                    status.HTTP_401_UNAUTHORIZED,
                    status.HTTP_403_FORBIDDEN,
                },
            )

    def test_invalid_transitions_do_not_change_persisted_state(self):
        invalid_transitions = [
            (PreparacionPedidoSector.Estado.PENDIENTE, PreparacionPedidoSector.Estado.PENDIENTE),
            (PreparacionPedidoSector.Estado.EN_PREPARACION, PreparacionPedidoSector.Estado.PENDIENTE),
            (PreparacionPedidoSector.Estado.EN_PREPARACION, PreparacionPedidoSector.Estado.EN_PREPARACION),
            (PreparacionPedidoSector.Estado.LISTO, PreparacionPedidoSector.Estado.EN_PREPARACION),
            (PreparacionPedidoSector.Estado.LISTO, PreparacionPedidoSector.Estado.PENDIENTE),
        ]
        self.client.force_authenticate(user=self.usuario_barra)
        preparacion = self.preparaciones[Sector.Nombre.BARRA]

        for estado_inicial, estado_solicitado in invalid_transitions:
            with self.subTest(
                estado_inicial=estado_inicial,
                estado_solicitado=estado_solicitado,
            ):
                PreparacionPedidoSector.objects.filter(pk=preparacion.pk).update(
                    estado=estado_inicial,
                )
                response = self.client.patch(
                    self.estado_url(preparacion),
                    {"estado": estado_solicitado},
                    format="json",
                )

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                preparacion.refresh_from_db()
                self.assertEqual(preparacion.estado, estado_inicial)

    def test_cooking_ready_is_derived_from_all_present_cooking_sectors(self):
        pizza = self.preparaciones[Sector.Nombre.PIZZA]
        platos = self.preparaciones[Sector.Nombre.PLATOS]

        pizza.estado = PreparacionPedidoSector.Estado.LISTO
        pizza.save(update_fields=["estado"])
        self.assertFalse(self.pedido.cocina_lista)

        platos.estado = PreparacionPedidoSector.Estado.LISTO
        platos.save(update_fields=["estado"])
        self.assertTrue(self.pedido.cocina_lista)

        self.preparaciones[Sector.Nombre.BARRA].estado = (
            PreparacionPedidoSector.Estado.EN_PREPARACION
        )
        self.preparaciones[Sector.Nombre.BARRA].save(update_fields=["estado"])
        self.assertTrue(self.pedido.cocina_lista)

    def test_cooking_ready_for_orders_with_only_one_cooking_sector(self):
        for numero_mesa, sector in [
            (31, self.pizza),
            (32, self.platos),
        ]:
            with self.subTest(sector=sector.nombre):
                mesa = Mesa.objects.create(numero=numero_mesa)
                cuenta = Cuenta.objects.create(mesa=mesa)
                pedido = Pedido.objects.create(
                    mesa=mesa,
                    mozo=self.mozo,
                    cuenta=cuenta,
                )
                producto = self.detalles[sector.nombre][0].producto
                DetallePedido.objects.create(
                    pedido=pedido,
                    producto=producto,
                    cantidad=1,
                )
                preparacion = PreparacionPedidoSector.objects.create(
                    pedido=pedido,
                    sector=sector,
                )

                self.assertEqual(
                    list(
                        pedido.preparaciones_sectoriales.values_list(
                            "sector__nombre",
                            flat=True,
                        )
                    ),
                    [sector.nombre],
                )
                preparacion.estado = PreparacionPedidoSector.Estado.LISTO
                preparacion.save(update_fields=["estado"])
                self.assertTrue(pedido.cocina_lista)

    def test_bar_preparation_does_not_participate_in_cooking_ready(self):
        self.preparaciones[Sector.Nombre.PIZZA].delete()
        self.preparaciones[Sector.Nombre.PLATOS].delete()
        self.preparaciones[Sector.Nombre.BARRA].estado = (
            PreparacionPedidoSector.Estado.LISTO
        )
        self.preparaciones[Sector.Nombre.BARRA].save(update_fields=["estado"])
        self.assertFalse(self.pedido.cocina_lista)

    def test_cooking_preparations_change_independently(self):
        pizza = self.preparaciones[Sector.Nombre.PIZZA]
        platos = self.preparaciones[Sector.Nombre.PLATOS]
        self.client.force_authenticate(user=self.cocina_pizza)

        response = self.client.patch(
            self.estado_url(pizza),
            {"estado": PreparacionPedidoSector.Estado.EN_PREPARACION},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        platos.refresh_from_db()
        self.assertEqual(platos.estado, PreparacionPedidoSector.Estado.PENDIENTE)

        response = self.client.patch(
            self.estado_url(pizza),
            {"estado": PreparacionPedidoSector.Estado.LISTO},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        platos.refresh_from_db()
        self.assertEqual(platos.estado, PreparacionPedidoSector.Estado.PENDIENTE)
        self.assertFalse(self.pedido.cocina_lista)

        self.client.force_authenticate(user=self.cocina_platos)
        for estado in [
            PreparacionPedidoSector.Estado.EN_PREPARACION,
            PreparacionPedidoSector.Estado.LISTO,
        ]:
            response = self.client.patch(
                self.estado_url(platos),
                {"estado": estado},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)

        pizza.refresh_from_db()
        platos.refresh_from_db()
        self.assertEqual(pizza.estado, PreparacionPedidoSector.Estado.LISTO)
        self.assertEqual(platos.estado, PreparacionPedidoSector.Estado.LISTO)
        self.assertTrue(self.pedido.cocina_lista)

    def test_preparation_uses_only_accepted_cancellations_and_keeps_original_quantity(self):
        detalle = self.detalles[Sector.Nombre.BARRA][0]
        detalle.cantidad = 6
        detalle.save(update_fields=["cantidad"])
        for estado, cantidad in [
            (SolicitudCancelacionDetalle.Estado.ACEPTADA, 2),
            (SolicitudCancelacionDetalle.Estado.PENDIENTE, 1),
            (SolicitudCancelacionDetalle.Estado.RECHAZADA, 1),
        ]:
            SolicitudCancelacionDetalle.objects.create(
                detalle=detalle,
                solicitante=self.mozo,
                clave_idempotencia=uuid4(),
                cantidad=cantidad,
                motivo=f"Cancelación {estado.lower()}",
                estado=estado,
                resuelto_por=(
                    self.usuario_barra
                    if estado != SolicitudCancelacionDetalle.Estado.PENDIENTE
                    else None
                ),
            )
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        barra = self.preparaciones_visibles(response)[Sector.Nombre.BARRA]
        product = next(
            item for item in barra["detalles"] if item["id"] == detalle.pk
        )
        self.assertEqual(product["cantidad"], 4)
        self.assertEqual(product["cantidad_original"], 6)

        SolicitudCancelacionDetalle.objects.create(
            detalle=detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Otra cancelación aceptada",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
            resuelto_por=self.usuario_barra,
        )
        updated = self.client.get(self.list_url)
        product = next(
            item
            for item in self.preparaciones_visibles(updated)[
                Sector.Nombre.BARRA
            ]["detalles"]
            if item["id"] == detalle.pk
        )
        self.assertEqual(product["cantidad"], 3)

    def test_cancelar_todo_un_origen_oculta_tarea_y_no_genera_aviso_vacio(self):
        detalles_barra = self.detalles[Sector.Nombre.BARRA]
        for detalle in detalles_barra:
            SolicitudCancelacionDetalle.objects.create(
                detalle=detalle,
                solicitante=self.mozo,
                clave_idempotencia=uuid4(),
                cantidad=detalle.cantidad,
                motivo="Cancelación total",
                estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
                resuelto_por=self.usuario_barra,
            )

        self.client.force_authenticate(user=self.usuario_barra)
        barra_response = self.client.get(self.list_url)
        self.assertEqual(barra_response.status_code, status.HTTP_200_OK)
        self.assertEqual(barra_response.data, [])
        stale_transition = self.client.patch(
            self.estado_url(self.preparaciones[Sector.Nombre.BARRA]),
            {"estado": PreparacionPedidoSector.Estado.LISTO},
            format="json",
        )
        self.assertEqual(stale_transition.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(
            AvisoRetiro.objects.filter(
                pedido=self.pedido,
                origen=AvisoRetiro.Origen.BARRA,
            ).exists(),
        )

        self.client.force_authenticate(user=self.cocina_pizza)
        pizza_response = self.client.get(self.list_url)
        self.assertEqual(
            set(self.preparaciones_visibles(pizza_response)),
            {Sector.Nombre.PIZZA},
        )

    def test_preparaciones_se_ordenan_por_fecha_y_id_sin_depender_del_estado(self):
        pedidos = [self.pedido]
        for numero in [31, 32]:
            mesa = Mesa.objects.create(numero=numero)
            cuenta = Cuenta.objects.create(mesa=mesa)
            pedido = Pedido.objects.create(
                mesa=mesa,
                cuenta=cuenta,
                mozo=self.mozo,
            )
            producto = Producto.objects.create(
                nombre=f"Barra orden {numero}",
                precio=Decimal("100.00"),
                categoria=self.categoria,
                sector_destino=self.barra,
            )
            DetallePedido.objects.create(
                pedido=pedido,
                producto=producto,
                cantidad=1,
            )
            PreparacionPedidoSector.objects.create(
                pedido=pedido,
                sector=self.barra,
            )
            pedidos.append(pedido)

        base = timezone.now()
        for pedido, seconds in zip(pedidos, [20, 0, 10]):
            Pedido.objects.filter(pk=pedido.pk).update(
                fecha_creacion=base + timedelta(seconds=seconds),
            )
        self.preparaciones[Sector.Nombre.BARRA].estado = (
            PreparacionPedidoSector.Estado.EN_PREPARACION
        )
        self.preparaciones[Sector.Nombre.BARRA].save(update_fields=["estado"])
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.get(self.list_url)

        self.assertEqual(
            [item["pedido"] for item in response.data],
            [pedidos[1].pk, pedidos[2].pk, pedidos[0].pk],
        )


class RetiroPedidoAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.platos = Sector.objects.create(nombre=Sector.Nombre.PLATOS)
        self.mozo = User.objects.create_user(
            username="mozo_retiro",
            password="test-password-123",
            first_name="Ana",
            last_name="Gomez",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.otro_mozo = User.objects.create_user(
            username="mozo_sin_nombre",
            password="test-password-123",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.usuario_barra = User.objects.create_user(
            username="barra_retiro",
            password="test-password-123",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.otra_barra = User.objects.create_user(
            username="otra_barra_retiro",
            password="test-password-123",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.cocina_pizza = User.objects.create_user(
            username="cocina_pizza_retiro",
            password="test-password-123",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )
        self.cocina_platos = User.objects.create_user(
            username="cocina_platos_retiro",
            password="test-password-123",
            rol=User.Rol.COCINA,
            sector=self.platos,
        )
        self.admin = User.objects.create_user(
            username="admin_retiro",
            password="test-password-123",
            rol=User.Rol.ADMINISTRADOR,
        )
        self.categoria = Categoria.objects.create(nombre="Productos retiro")
        self.control_url = reverse("barra-retiros-list")
        self.avisos_url = reverse("aviso-retiro-list")

    def crear_pedido(
        self,
        sectores,
        numero_mesa,
        mozo=None,
        zona=Mesa.Zona.SALON,
    ):
        mesa = Mesa.objects.create(numero=numero_mesa, zona=zona)
        cuenta = Cuenta.objects.create(mesa=mesa)
        pedido = Pedido.objects.create(
            mesa=mesa,
            mozo=mozo or self.mozo,
            cuenta=cuenta,
        )
        preparaciones = {}
        for sector in sectores:
            producto = Producto.objects.create(
                nombre=f"Producto {sector.nombre} mesa {numero_mesa}",
                precio=Decimal("1000.00"),
                categoria=self.categoria,
                sector_destino=sector,
            )
            DetallePedido.objects.create(
                pedido=pedido,
                producto=producto,
                cantidad=1,
            )
            preparaciones[sector.nombre] = PreparacionPedidoSector.objects.create(
                pedido=pedido,
                sector=sector,
            )
        return pedido, preparaciones

    def estado_url(self, preparacion):
        return reverse(
            "detalle-preparacion-estado",
            args=[preparacion.pk],
        )

    def confirmacion_url(self, pedido):
        return reverse("barra-retiro-confirmar", args=[pedido.pk])

    def aviso_leido_url(self, aviso):
        return reverse("aviso-retiro-marcar-leido", args=[aviso.pk])

    def marcar_lista(self, preparacion):
        usuarios = {
            Sector.Nombre.BARRA: self.usuario_barra,
            Sector.Nombre.PIZZA: self.cocina_pizza,
            Sector.Nombre.PLATOS: self.cocina_platos,
        }
        self.client.force_authenticate(
            user=usuarios[preparacion.sector.nombre],
        )
        estados = (
            [PreparacionPedidoSector.Estado.LISTO]
            if preparacion.sector.nombre == Sector.Nombre.BARRA
            else [
                PreparacionPedidoSector.Estado.EN_PREPARACION,
                PreparacionPedidoSector.Estado.LISTO,
            ]
        )
        for estado in estados:
            response = self.client.patch(
                self.estado_url(preparacion),
                {"estado": estado},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def confirmar_retiro(self, pedido, usuario=None):
        self.client.force_authenticate(user=usuario or self.usuario_barra)
        return self.client.post(self.confirmacion_url(pedido), format="json")

    def test_barra_only_ready_creates_only_barra_notice(self):
        pedido, preparaciones = self.crear_pedido(
            [self.barra],
            47,
            zona=Mesa.Zona.VEREDA_A,
        )

        self.marcar_lista(preparaciones[Sector.Nombre.BARRA])

        pedido.refresh_from_db()
        avisos = list(AvisoRetiro.objects.filter(pedido=pedido))
        self.assertEqual(len(avisos), 1)
        aviso = avisos[0]
        self.assertEqual(aviso.origen, AvisoRetiro.Origen.BARRA)
        self.assertEqual(aviso.generado_por, self.usuario_barra)
        self.assertEqual(aviso.destinatario, self.mozo)
        self.assertEqual(aviso.mensaje, "Vereda A · Mesa 47 — Barra lista")
        self.assertNotEqual(pedido.mesa_id, pedido.mesa.numero)

    def test_kitchen_only_order_can_be_manually_confirmed_while_preparations_are_pending(self):
        pedido, preparaciones = self.crear_pedido(
            [self.pizza, self.platos],
            48,
        )

        pedido.refresh_from_db()
        self.assertFalse(pedido.cocina_lista)
        self.assertFalse(AvisoRetiro.objects.filter(pedido=pedido).exists())

        self.client.force_authenticate(user=self.usuario_barra)
        response = self.client.get(self.control_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data[0]["mesa"], 48)
        self.assertEqual(response.data[0]["zona"], Mesa.Zona.SALON)
        self.assertEqual(response.data[0]["identificacion"], "Salón · Mesa 48")
        self.assertEqual(response.data[0]["pedido"], pedido.pk)
        self.assertEqual(response.data[0]["mozo_id"], self.mozo.pk)
        self.assertEqual(response.data[0]["mozo_nombre"], "Ana Gomez")
        self.assertEqual(
            response.data[0]["productos_cocina"],
            [
                {
                    "producto_nombre": f"Producto {Sector.Nombre.PIZZA} mesa 48",
                    "cantidad": 1,
                    "sector": Sector.Nombre.PIZZA,
                },
                {
                    "producto_nombre": f"Producto {Sector.Nombre.PLATOS} mesa 48",
                    "cantidad": 1,
                    "sector": Sector.Nombre.PLATOS,
                },
            ],
        )
        self.assertNotIn("precio_unitario", response.data[0])
        self.assertNotIn(
            "precio_unitario",
            response.data[0]["productos_cocina"][0],
        )
        confirmation = self.confirmar_retiro(pedido)
        self.assertEqual(confirmation.status_code, status.HTTP_200_OK)
        for preparacion in preparaciones.values():
            preparacion.refresh_from_db()
            self.assertEqual(
                preparacion.estado,
                PreparacionPedidoSector.Estado.PENDIENTE,
            )
        self.assertEqual(self.client.get(self.control_url).data, [])
        aviso = AvisoRetiro.objects.get(pedido=pedido)
        self.assertEqual(aviso.origen, AvisoRetiro.Origen.COCINA)
        self.assertEqual(aviso.mensaje, "Salón · Mesa 48 — Cocina lista")

    def test_mixed_barra_can_be_ready_while_kitchen_is_pending(self):
        pedido, preparaciones = self.crear_pedido(
            [self.barra, self.pizza],
            49,
        )

        self.client.force_authenticate(user=self.usuario_barra)
        pending_items = self.client.get(self.control_url)
        self.assertEqual(len(pending_items.data), 1)
        self.assertEqual(
            pending_items.data[0]["productos_cocina"][0]["sector"],
            Sector.Nombre.PIZZA,
        )

        self.marcar_lista(preparaciones[Sector.Nombre.BARRA])
        self.assertTrue(
            AvisoRetiro.objects.filter(
                pedido=pedido,
                origen=AvisoRetiro.Origen.BARRA,
            ).exists(),
        )

    def test_recepcion_usa_cantidad_vigente_y_no_oculta_otro_origen(self):
        pedido, _ = self.crear_pedido([self.barra, self.pizza], 105)
        detalle_barra = pedido.detalles.get(
            sector_destino=self.barra,
        )
        detalle_barra.cantidad = 6
        detalle_barra.save(update_fields=["cantidad"])
        for estado, cantidad in [
            (SolicitudCancelacionDetalle.Estado.ACEPTADA, 2),
            (SolicitudCancelacionDetalle.Estado.PENDIENTE, 1),
            (SolicitudCancelacionDetalle.Estado.RECHAZADA, 1),
        ]:
            SolicitudCancelacionDetalle.objects.create(
                detalle=detalle_barra,
                solicitante=self.mozo,
                clave_idempotencia=uuid4(),
                cantidad=cantidad,
                motivo=f"Cancelación {estado.lower()}",
                estado=estado,
                resuelto_por=(
                    self.usuario_barra
                    if estado != SolicitudCancelacionDetalle.Estado.PENDIENTE
                    else None
                ),
            )
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.get(self.control_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        order = next(item for item in response.data if item["pedido"] == pedido.pk)
        self.assertEqual(
            order["productos_cocina"],
            [
                {
                    "producto_nombre": f"Producto {Sector.Nombre.PIZZA} mesa 105",
                    "cantidad": 1,
                    "sector": Sector.Nombre.PIZZA,
                },
            ],
        )

    def test_cocina_totalmente_cancelada_no_aparece_ni_admite_aviso(self):
        pedido, _ = self.crear_pedido([self.pizza, self.platos], 106)
        for detalle in pedido.detalles.all():
            SolicitudCancelacionDetalle.objects.create(
                detalle=detalle,
                solicitante=self.mozo,
                clave_idempotencia=uuid4(),
                cantidad=detalle.cantidad,
                motivo="Cancelación total",
                estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
                resuelto_por=self.usuario_barra,
            )

        self.client.force_authenticate(user=self.cocina_pizza)
        preparation_response = self.client.get(
            reverse("detalle-preparacion-list"),
        )
        self.assertEqual(preparation_response.status_code, status.HTTP_200_OK)
        self.assertEqual(preparation_response.data, [])

        self.client.force_authenticate(user=self.usuario_barra)
        response = self.client.get(self.control_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(
            any(item["pedido"] == pedido.pk for item in response.data),
        )
        confirmation = self.confirmar_retiro(pedido)
        self.assertEqual(confirmation.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            AvisoRetiro.objects.filter(
                pedido=pedido,
                origen=AvisoRetiro.Origen.COCINA,
            ).exists(),
        )

    def test_recepciones_se_ordenan_por_llegada_y_id_estable(self):
        pedidos = []
        preparaciones = {}
        for numero in [107, 108, 109]:
            pedido, preparaciones_pedido = self.crear_pedido(
                [self.pizza],
                numero,
            )
            pedidos.append(pedido)
            preparaciones[pedido.pk] = preparaciones_pedido

        base = timezone.now()
        for pedido, seconds in zip(pedidos, [20, 0, 10]):
            Pedido.objects.filter(pk=pedido.pk).update(
                fecha_creacion=base + timedelta(seconds=seconds),
            )
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.get(self.control_url)

        self.assertEqual(
            [item["pedido"] for item in response.data],
            [pedidos[1].pk, pedidos[2].pk, pedidos[0].pk],
        )
        preparacion_cocina = preparaciones[pedidos[1].pk][
            Sector.Nombre.PIZZA
        ]
        preparacion_cocina.refresh_from_db()
        self.assertEqual(
            preparacion_cocina.estado,
            PreparacionPedidoSector.Estado.PENDIENTE,
        )

        updated = self.client.get(self.control_url)
        self.assertEqual(
            [item["pedido"] for item in updated.data],
            [pedidos[1].pk, pedidos[2].pk, pedidos[0].pk],
        )

    def test_kitchen_only_products_from_both_sectors_do_not_require_digital_readiness(self):
        pedido, preparaciones = self.crear_pedido(
            [self.pizza, self.platos],
            50,
        )

        response = self.confirmar_retiro(pedido)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        pedido.refresh_from_db()
        self.assertFalse(pedido.cocina_lista)
        self.assertEqual(AvisoRetiro.objects.filter(pedido=pedido).count(), 1)
        self.assertTrue(
            all(
                preparacion.estado == PreparacionPedidoSector.Estado.PENDIENTE
                for preparacion in preparaciones.values()
            ),
        )

    def test_mixed_order_can_confirm_cocina_while_barra_is_pending(self):
        pedido, preparaciones = self.crear_pedido([self.barra, self.pizza], 51)

        response = self.confirmar_retiro(pedido)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AvisoRetiro.objects.get(pedido=pedido).origen,
            AvisoRetiro.Origen.COCINA,
        )
        self.assertEqual(len(self.client.get(self.control_url).data), 0)
        barra_tasks = self.client.get(
            reverse("detalle-preparacion-list"),
        ).data
        self.assertEqual(len(barra_tasks), 1)
        self.assertEqual(barra_tasks[0]["estado"], "PENDIENTE")
        self.assertEqual(
            preparaciones[Sector.Nombre.BARRA].estado,
            PreparacionPedidoSector.Estado.PENDIENTE,
        )

    def test_both_origins_are_independent_in_either_completion_order(self):
        barra_first, barra_first_preparations = self.crear_pedido(
            [self.barra, self.pizza],
            63,
        )
        self.marcar_lista(barra_first_preparations[Sector.Nombre.BARRA])
        self.assertEqual(
            len(self.client.get(self.control_url).data),
            1,
            "Barra listo no debe retirar la tarea de recepción de Cocina.",
        )
        self.assertEqual(
            self.confirmar_retiro(barra_first).status_code,
            status.HTTP_200_OK,
        )

        cocina_first, cocina_first_preparations = self.crear_pedido(
            [self.barra, self.platos],
            64,
        )
        self.assertEqual(
            self.confirmar_retiro(cocina_first).status_code,
            status.HTTP_200_OK,
        )
        self.client.force_authenticate(user=self.usuario_barra)
        barra_tasks = self.client.get(
            reverse("detalle-preparacion-list"),
        ).data
        self.assertTrue(any(
            task["pedido"] == cocina_first.pk
            and task["estado"] == "PENDIENTE"
            for task in barra_tasks
        ))
        self.marcar_lista(cocina_first_preparations[Sector.Nombre.BARRA])

        for pedido in [barra_first, cocina_first]:
            self.assertEqual(
                set(
                    AvisoRetiro.objects.filter(pedido=pedido).values_list(
                        "origen",
                        flat=True,
                    ),
                ),
                {AvisoRetiro.Origen.BARRA, AvisoRetiro.Origen.COCINA},
            )
            self.assertEqual(
                AvisoRetiro.objects.filter(pedido=pedido).count(),
                2,
            )
        self.client.force_authenticate(user=self.mozo)
        notices = self.client.get(self.avisos_url).data
        self.assertEqual(len(notices), 4)
        self.assertEqual(
            {
                (notice["pedido"], notice["origen"])
                for notice in notices
            },
            {
                (pedido.pk, origin)
                for pedido in [barra_first, cocina_first]
                for origin in [
                    AvisoRetiro.Origen.BARRA,
                    AvisoRetiro.Origen.COCINA,
                ]
            },
        )
        self.assertIn(
            "Salón · Mesa 63 — Barra lista",
            {notice["mensaje"] for notice in notices},
        )
        self.assertIn(
            "Salón · Mesa 63 — Cocina lista",
            {notice["mensaje"] for notice in notices},
        )

    def test_database_enforces_one_notice_per_origin_and_one_ambiguous_notice(self):
            pedido, _ = self.crear_pedido([self.barra, self.pizza], 66)
            AvisoRetiro.objects.create(
                pedido=pedido,
                origen=AvisoRetiro.Origen.BARRA,
                destinatario=self.mozo,
                mensaje="Barra",
            )
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    AvisoRetiro.objects.create(
                        pedido=pedido,
                        origen=AvisoRetiro.Origen.BARRA,
                        destinatario=self.mozo,
                        mensaje="Duplicado",
                    )
            AvisoRetiro.objects.create(
                pedido=pedido,
                origen=None,
                destinatario=self.mozo,
                mensaje="Origen histórico desconocido",
            )
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    AvisoRetiro.objects.create(
                        pedido=pedido,
                        origen=None,
                        destinatario=self.mozo,
                        mensaje="Duplicado ambiguo",
                    )

    def test_kitchen_only_order_does_not_require_digital_preparation_records(self):
        pedido, _ = self.crear_pedido([self.pizza], 52)
        pedido.preparaciones_sectoriales.all().delete()

        response = self.confirmar_retiro(pedido)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(AvisoRetiro.objects.filter(pedido=pedido).count(), 1)

    def test_order_without_preparations_cannot_be_enabled_or_listed(self):
        pedido, _ = self.crear_pedido([], 53)

        response = self.confirmar_retiro(pedido)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(self.control_url).data, [])
        self.assertFalse(AvisoRetiro.objects.filter(pedido=pedido).exists())

    def test_repeated_confirmation_preserves_original_bar_user_and_timestamp(self):
        pedido, _ = self.crear_pedido([self.pizza], 54)
        first_response = self.confirmar_retiro(pedido)
        self.assertEqual(first_response.status_code, status.HTTP_200_OK)

        aviso = AvisoRetiro.objects.get(
            pedido=pedido,
            origen=AvisoRetiro.Origen.COCINA,
        )
        fecha_aviso_original = aviso.fecha_creacion
        self.assertEqual(self.client.get(self.control_url).data, [])
        otro_usuario = self.otra_barra
        second_response = self.confirmar_retiro(pedido, otro_usuario)

        self.assertEqual(second_response.status_code, status.HTTP_200_OK)
        aviso.refresh_from_db()
        self.assertEqual(aviso.generado_por, self.usuario_barra)
        self.assertEqual(aviso.fecha_creacion, fecha_aviso_original)
        self.assertEqual(AvisoRetiro.objects.filter(pedido=pedido).count(), 1)

    def test_confirming_after_account_closes_does_not_revalidate_order_creation(self):
        pedido, preparaciones = self.crear_pedido([self.pizza], 55)
        self.marcar_lista(preparaciones[Sector.Nombre.PIZZA])
        pedido.cuenta.cerrar()

        response = self.confirmar_retiro(pedido)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_notice_failure_rolls_back_retiro_habilitation(self):
        pedido, preparaciones = self.crear_pedido([self.pizza], 56)
        self.marcar_lista(preparaciones[Sector.Nombre.PIZZA])
        self.client.force_authenticate(user=self.usuario_barra)

        with patch.object(AvisoRetiro, "save", side_effect=RuntimeError("fallo")):
            with self.assertRaises(RuntimeError):
                self.client.post(self.confirmacion_url(pedido), format="json")

        self.assertFalse(AvisoRetiro.objects.filter(pedido=pedido).exists())

    def test_bar_control_uses_username_when_waiter_has_no_name(self):
        pedido, preparaciones = self.crear_pedido(
            [self.pizza],
            57,
            mozo=self.otro_mozo,
        )
        self.marcar_lista(preparaciones[Sector.Nombre.PIZZA])
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.get(self.control_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        pedido_data = next(
            item for item in response.data if item["pedido"] == pedido.pk
        )
        self.assertEqual(pedido_data["mozo_id"], self.otro_mozo.pk)
        self.assertEqual(pedido_data["mozo_nombre"], self.otro_mozo.username)

    def test_notice_list_is_mozo_only_and_filtered_by_authenticated_user(self):
        primer_pedido, primer_preparaciones = self.crear_pedido(
            [self.pizza],
            57,
            mozo=self.mozo,
        )
        segundo_pedido, segundo_preparaciones = self.crear_pedido(
            [self.platos],
            58,
            mozo=self.otro_mozo,
        )
        self.marcar_lista(primer_preparaciones[Sector.Nombre.PIZZA])
        self.confirmar_retiro(primer_pedido)
        self.marcar_lista(segundo_preparaciones[Sector.Nombre.PLATOS])
        self.confirmar_retiro(segundo_pedido)

        self.client.force_authenticate(user=self.mozo)
        response = self.client.get(
            self.avisos_url,
            {"destinatario": self.otro_mozo.pk},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["pedido"], primer_pedido.pk)
        self.assertEqual(response.data[0]["origen"], AvisoRetiro.Origen.COCINA)
        self.assertEqual(
            response.data[0]["mensaje"],
            "Salón · Mesa 57 — Cocina lista",
        )
        self.assertFalse(response.data[0]["leido"])

        self.client.force_authenticate(user=self.otro_mozo)
        response = self.client.get(self.avisos_url)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["pedido"], segundo_pedido.pk)
        self.assertEqual(
            response.data[0]["mensaje"],
            "Salón · Mesa 58 — Cocina lista",
        )
        self.assertFalse(response.data[0]["leido"])

    def test_reading_one_origin_notice_does_not_mark_the_other_as_read(self):
        pedido, preparaciones = self.crear_pedido([self.barra, self.pizza], 61)
        self.marcar_lista(preparaciones[Sector.Nombre.BARRA])
        self.confirmar_retiro(pedido)

        self.client.force_authenticate(user=self.mozo)
        notices = self.client.get(self.avisos_url).data
        self.assertEqual(len(notices), 2)
        barra_notice = AvisoRetiro.objects.get(
            pedido=pedido,
            origen=AvisoRetiro.Origen.BARRA,
        )
        marked = self.client.post(self.aviso_leido_url(barra_notice), format="json")
        self.assertEqual(marked.status_code, status.HTTP_200_OK)
        self.assertEqual(marked.data, {"actualizados": 1})
        self.client.force_authenticate(user=self.otro_mozo)
        self.assertEqual(
            self.client.post(
                self.aviso_leido_url(
                    AvisoRetiro.objects.get(
                        pedido=pedido,
                        origen=AvisoRetiro.Origen.COCINA,
                    ),
                ),
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.client.force_authenticate(user=self.mozo)
        notices = self.client.get(self.avisos_url).data
        self.assertTrue(next(
            notice for notice in notices
            if notice["origen"] == AvisoRetiro.Origen.BARRA
        )["leido"])
        self.assertFalse(next(
            notice for notice in notices
            if notice["origen"] == AvisoRetiro.Origen.COCINA
        )["leido"])
        barra_notice.refresh_from_db()
        self.assertIsNotNone(barra_notice.leido_en)
        self.assertIsNone(
            AvisoRetiro.objects.get(
                pedido=pedido,
                origen=AvisoRetiro.Origen.COCINA,
            ).leido_en,
        )

    def test_retirement_notice_routes_are_mozo_only(self):
        pedido, _ = self.crear_pedido([self.pizza], 59)
        self.assertEqual(
            self.confirmar_retiro(pedido).status_code,
            status.HTTP_200_OK,
        )
        aviso = AvisoRetiro.objects.get(pedido=pedido)
        for usuario in [
            self.usuario_barra,
            self.cocina_pizza,
            self.admin,
            None,
        ]:
            with self.subTest(usuario=usuario):
                self.client.force_authenticate(user=usuario)
                for response in [
                    self.client.get(self.avisos_url),
                    self.client.post(
                        self.aviso_leido_url(
                            aviso,
                        ),
                        format="json",
                    ),
                ]:
                    self.assertIn(
                        response.status_code,
                        {
                            status.HTTP_401_UNAUTHORIZED,
                            status.HTTP_403_FORBIDDEN,
                        },
                    )

    def test_bar_control_and_confirmation_are_exclusive_to_barra(self):
        pedido, preparaciones = self.crear_pedido([self.pizza], 60)
        self.marcar_lista(preparaciones[Sector.Nombre.PIZZA])

        for usuario in [self.mozo, self.cocina_pizza, self.admin]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                self.assertEqual(
                    self.client.get(self.control_url).status_code,
                    status.HTTP_403_FORBIDDEN,
                )
                self.assertEqual(
                    self.client.post(
                        self.confirmacion_url(pedido),
                        format="json",
                    ).status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        self.client.force_authenticate(user=self.usuario_barra)
        self.assertEqual(
            self.client.get(self.avisos_url).status_code,
            status.HTTP_403_FORBIDDEN,
        )


class AvisoRetiroOriginMigrationTests(TransactionTestCase):
    migrate_from = [("pedidos", "0012_lecturanotificacioncancelacion")]
    migrate_to = [
        ("pedidos", "0013_remove_avisoretiro_unique_aviso_retiro_por_pedido_and_more"),
    ]

    def setUp(self):
        executor = MigrationExecutor(connection)
        destinos_originales = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(destinos_originales))
        executor.migrate(self.migrate_from)
        old_apps = executor.loader.project_state(
            self.migrate_from + executor.loader.graph.leaf_nodes("usuarios")
        ).apps
        SectorHistorico = old_apps.get_model("usuarios", "Sector")
        UserHistorico = old_apps.get_model("usuarios", "User")
        MesaHistorica = old_apps.get_model("pedidos", "Mesa")
        CuentaHistorica = old_apps.get_model("pedidos", "Cuenta")
        PedidoHistorico = old_apps.get_model("pedidos", "Pedido")
        AvisoHistorico = old_apps.get_model("pedidos", "AvisoRetiro")
        CategoriaHistorica = old_apps.get_model("productos", "Categoria")
        ProductoHistorico = old_apps.get_model("productos", "Producto")
        DetalleHistorico = old_apps.get_model("pedidos", "DetallePedido")

        barra = SectorHistorico.objects.create(nombre="BARRA")
        pizza = SectorHistorico.objects.create(nombre="PIZZA")
        mozo = UserHistorico.objects.create(
            username="mozo_aviso_historico",
            password="",
            rol="MOZO",
        )
        categoria = CategoriaHistorica.objects.create(nombre="Histórico")
        leido_en = timezone.now()

        def crear_aviso(numero_mesa, sectores):
            mesa = MesaHistorica.objects.create(numero=numero_mesa)
            cuenta = CuentaHistorica.objects.create(mesa=mesa)
            pedido = PedidoHistorico.objects.create(
                mesa=mesa,
                mozo=mozo,
                cuenta=cuenta,
                retiro_habilitado_en=leido_en,
                retiro_habilitado_por=mozo,
            )
            for sector in sectores:
                producto = ProductoHistorico.objects.create(
                    nombre=f"Histórico {numero_mesa} {sector.nombre}",
                    precio=Decimal("100.00"),
                    categoria=categoria,
                    sector_destino=sector,
                )
                DetalleHistorico.objects.create(
                    pedido=pedido,
                    producto=producto,
                    sector_destino=sector,
                    cantidad=1,
                    precio_unitario=Decimal("100.00"),
                )
            AvisoHistorico.objects.create(
                pedido=pedido,
                destinatario=mozo,
                mensaje=f"Salón · Mesa {numero_mesa}",
                leido_en=leido_en,
            )
            return pedido.pk

        self.pedido_barra = crear_aviso(1, [barra])
        self.pedido_mixto = crear_aviso(2, [barra, pizza])
        self.pedido_ambiguo = crear_aviso(3, [])
        self.fecha_lectura = leido_en

        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        migrated_apps = executor.loader.project_state(self.migrate_to).apps
        AvisoActual = migrated_apps.get_model("pedidos", "AvisoRetiro")
        self.avisos = {
            aviso.pedido_id: aviso
            for aviso in AvisoActual.objects.all()
        }

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_migration_preserves_notice_data_and_classifies_only_proven_origins(self):
        self.assertEqual(len(self.avisos), 3)
        barra = self.avisos[self.pedido_barra]
        self.assertEqual(barra.origen, "BARRA")
        self.assertEqual(barra.mensaje, "Salón · Mesa 1 — Barra lista")

        cocina = self.avisos[self.pedido_mixto]
        self.assertEqual(cocina.origen, "COCINA")
        self.assertEqual(cocina.mensaje, "Salón · Mesa 2 — Cocina lista")

        ambiguo = self.avisos[self.pedido_ambiguo]
        self.assertIsNone(ambiguo.origen)
        self.assertEqual(ambiguo.mensaje, "Salón · Mesa 3")
        for aviso in self.avisos.values():
            self.assertEqual(aviso.destinatario_id, barra.destinatario_id)
            self.assertEqual(aviso.generado_por_id, barra.destinatario_id)
            self.assertEqual(aviso.leido_en, self.fecha_lectura)


class CuentaConsumoAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.mozo = User.objects.create_user(
            username="consumo_mozo",
            password="test-password",
            first_name="Ana",
            last_name="Gomez",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.otro_mozo = User.objects.create_user(
            username="consumo_otro_mozo",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.usuario_barra = User.objects.create_user(
            username="consumo_barra",
            password="test-password",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.admin = User.objects.create_user(
            username="consumo_admin",
            password="test-password",
            rol=User.Rol.ADMINISTRADOR,
        )
        self.cocina = User.objects.create_user(
            username="consumo_cocina",
            password="test-password",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )
        self.mesa = Mesa.objects.create(
            numero=71,
            zona=Mesa.Zona.VEREDA_A,
        )
        self.cuenta = Cuenta.objects.create(
            mesa=self.mesa,
            mozo_responsable=self.mozo,
        )
        self.categoria = Categoria.objects.create(nombre="Bebidas consumo")
        self.producto = Producto.objects.create(
            nombre="Limonada consumo",
            precio=Decimal("1200.00"),
            categoria=self.categoria,
            sector_destino=self.barra,
        )
        self.url = reverse("cuenta-consumo", args=[self.cuenta.pk])

    def crear_pedido(self, autor, cantidad=1, producto=None):
        pedido = Pedido.objects.create(
            mesa=self.mesa,
            cuenta=self.cuenta,
            mozo=self.mozo,
            creado_por=autor,
        )
        DetallePedido.objects.create(
            pedido=pedido,
            producto=producto or self.producto,
            cantidad=cantidad,
        )
        if autor == self.usuario_barra:
            AvisoCargaBarra.objects.create(
                pedido=pedido,
                destinatario=self.mozo,
            )
        return pedido

    def consultar_como(self, usuario):
        self.client.force_authenticate(user=usuario)
        return self.client.get(self.url)

    def test_suma_pedidos_de_mozo_y_barra_usando_precios_guardados(self):
        pedido_mozo = self.crear_pedido(self.mozo, cantidad=2)
        self.producto.precio = Decimal("1900.00")
        self.producto.save()
        pedido_barra = self.crear_pedido(self.usuario_barra, cantidad=3)

        response = self.consultar_como(self.mozo)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], self.cuenta.pk)
        self.assertEqual(response.data["mesa"], self.mesa.pk)
        self.assertEqual(
            response.data["mesa_identificacion"],
            "Vereda A · Mesa 71",
        )
        self.assertEqual(
            response.data["responsable"],
            {"id": self.mozo.pk, "nombre": "Ana Gomez"},
        )
        self.assertEqual(
            {pedido["id"] for pedido in response.data["pedidos"]},
            {pedido_mozo.pk, pedido_barra.pk},
        )
        pedido_por_id = {
            pedido["id"]: pedido for pedido in response.data["pedidos"]
        }
        detalle_mozo = pedido_por_id[pedido_mozo.pk]["detalles"][0]
        self.assertEqual(Decimal(detalle_mozo["precio_unitario"]), Decimal("1200.00"))
        self.assertEqual(Decimal(detalle_mozo["subtotal"]), Decimal("2400.00"))
        self.assertFalse(pedido_por_id[pedido_mozo.pk]["agregado_por_barra"])
        self.assertEqual(pedido_por_id[pedido_mozo.pk]["autor_id"], self.mozo.pk)
        detalle_barra = pedido_por_id[pedido_barra.pk]["detalles"][0]
        self.assertEqual(Decimal(detalle_barra["precio_unitario"]), Decimal("1900.00"))
        self.assertEqual(Decimal(detalle_barra["subtotal"]), Decimal("5700.00"))
        self.assertTrue(pedido_por_id[pedido_barra.pk]["agregado_por_barra"])
        self.assertEqual(pedido_por_id[pedido_barra.pk]["autor_id"], self.usuario_barra.pk)
        self.assertEqual(pedido_por_id[pedido_barra.pk]["autor_nombre"], "consumo_barra")
        self.assertEqual(Decimal(response.data["total"]), Decimal("8100.00"))

    def test_incluye_producto_inactivo_con_nombre_y_precio_snapshot(self):
        pedido = self.crear_pedido(self.mozo, cantidad=2)
        self.producto.precio = Decimal("2500.00")
        self.producto.activo = False
        self.producto.save()

        response = self.consultar_como(self.mozo)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        detalle = response.data["pedidos"][0]["detalles"][0]
        self.assertEqual(response.data["pedidos"][0]["id"], pedido.pk)
        self.assertEqual(detalle["producto"], self.producto.pk)
        self.assertEqual(detalle["producto_nombre"], "Limonada consumo")
        self.assertEqual(Decimal(detalle["precio_unitario"]), Decimal("1200.00"))
        self.assertEqual(Decimal(detalle["subtotal"]), Decimal("2400.00"))

    def test_cuenta_cerrada_y_nueva_cuenta_de_la_misma_mesa_quedan_separadas(self):
        pedido_anterior = self.crear_pedido(self.mozo)
        self.cuenta.cerrar()
        cuenta_nueva = Cuenta.objects.create(
            mesa=self.mesa,
            mozo_responsable=self.otro_mozo,
        )
        Pedido.objects.create(
            mesa=self.mesa,
            cuenta=cuenta_nueva,
            mozo=self.otro_mozo,
            creado_por=self.otro_mozo,
        )
        DetallePedido.objects.create(
            pedido=cuenta_nueva.pedidos.get(),
            producto=self.producto,
            cantidad=4,
        )

        self.client.force_authenticate(user=self.usuario_barra)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_404_NOT_FOUND)
        self.url = reverse("cuenta-consumo", args=[cuenta_nueva.pk])
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["pedidos"]), 1)
        self.assertNotEqual(response.data["pedidos"][0]["id"], pedido_anterior.pk)
        self.assertEqual(Decimal(response.data["total"]), Decimal("4800.00"))

    def test_cuenta_inexistente_devuelve_not_found(self):
        self.client.force_authenticate(user=self.usuario_barra)

        response = self.client.get(
            reverse("cuenta-consumo", args=[self.cuenta.pk + 1000]),
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_cuenta_abierta_vacia_es_consultable_por_barra_y_total_es_cero(self):
        response = self.consultar_como(self.usuario_barra)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pedidos"], [])
        self.assertEqual(Decimal(response.data["total"]), Decimal("0.00"))

    def test_pedido_historico_sin_creado_por_usa_el_mozo_como_autor(self):
        pedido = Pedido.objects.create(
            mesa=self.mesa,
            cuenta=self.cuenta,
            mozo=self.mozo,
            creado_por=None,
        )
        DetallePedido.objects.create(
            pedido=pedido,
            producto=self.producto,
            cantidad=1,
        )

        response = self.consultar_como(self.mozo)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pedidos"][0]["autor_id"], self.mozo.pk)
        self.assertEqual(response.data["pedidos"][0]["autor_nombre"], "Ana Gomez")

    def test_responsable_sin_nombre_usa_username(self):
        self.mozo.first_name = ""
        self.mozo.last_name = ""
        self.mozo.save()

        response = self.consultar_como(self.mozo)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["responsable"],
            {"id": self.mozo.pk, "nombre": "consumo_mozo"},
        )

    def test_solo_mozo_responsable_y_barra_pueden_consultar_consumo(self):
        self.crear_pedido(self.mozo, cantidad=3)

        response_responsable = self.consultar_como(self.mozo)
        response_otro_mozo = self.consultar_como(self.otro_mozo)

        self.assertEqual(response_responsable.status_code, status.HTTP_200_OK)
        self.assertEqual(response_otro_mozo.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("pedidos", response_otro_mozo.data)
        self.assertEqual(
            self.consultar_como(self.usuario_barra).status_code,
            status.HTTP_200_OK,
        )

    def test_sin_responsable_solo_barra_puede_consultar(self):
        self.cuenta.mozo_responsable = None
        self.cuenta.save(update_fields=["mozo_responsable"])

        self.assertEqual(
            self.consultar_como(self.mozo).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        response_barra = self.consultar_como(self.usuario_barra)
        self.assertEqual(response_barra.status_code, status.HTTP_200_OK)
        self.assertIsNone(response_barra.data["responsable"])
        self.assertEqual(response_barra.data["pedidos"], [])

        self.client.force_authenticate(user=self.usuario_barra)
        carga = self.client.post(
            reverse("barra-carga-create"),
            {
                "mesa": self.mesa.pk,
                "cuenta": self.cuenta.pk,
                "detalles": [
                    {"producto": self.producto.pk, "cantidad": 1},
                ],
            },
            format="json",
        )
        self.assertEqual(carga.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(self.cuenta.pedidos.exists())

    def test_administrador_cocina_y_anonimos_no_pueden_consultar(self):
        for usuario in [self.admin, self.cocina]:
            with self.subTest(rol=usuario.rol):
                self.assertEqual(
                    self.consultar_como(usuario).status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        self.client.force_authenticate(user=None)
        response = self.client.get(self.url)
        self.assertIn(
            response.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )

    def test_carga_barra_se_identifica_por_aviso_aunque_cambie_rol_del_autor(self):
        pedido = self.crear_pedido(self.usuario_barra, cantidad=2)
        User.objects.filter(pk=self.usuario_barra.pk).update(
            rol=User.Rol.ADMINISTRADOR,
        )

        response = self.consultar_como(self.mozo)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        pedido_data = response.data["pedidos"][0]
        self.assertEqual(pedido_data["id"], pedido.pk)
        self.assertTrue(pedido_data["agregado_por_barra"])
        self.assertEqual(pedido_data["autor_id"], self.usuario_barra.pk)
        self.assertEqual(pedido_data["autor_nombre"], "consumo_barra")


class SolicitudCancelacionDetalleAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.platos = Sector.objects.create(nombre=Sector.Nombre.PLATOS)
        self.mozo = User.objects.create_user(
            username="cancelacion_mozo",
            password="ClaveSoloParaTests-2026",
            first_name="María",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.otro_mozo = User.objects.create_user(
            username="cancelacion_otro_mozo",
            password="ClaveSoloParaTests-2026",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.barra_user = User.objects.create_user(
            username="cancelacion_barra",
            password="ClaveSoloParaTests-2026",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.cocina_pizza = User.objects.create_user(
            username="cancelacion_pizza",
            password="ClaveSoloParaTests-2026",
            rol=User.Rol.COCINA,
            sector=self.pizza,
        )
        self.cocina_platos = User.objects.create_user(
            username="cancelacion_platos",
            password="ClaveSoloParaTests-2026",
            rol=User.Rol.COCINA,
            sector=self.platos,
        )
        self.admin = User.objects.create_user(
            username="cancelacion_admin",
            password="ClaveSoloParaTests-2026",
            rol=User.Rol.ADMINISTRADOR,
        )
        self.mesa = Mesa.objects.create(numero=91, zona=Mesa.Zona.SALON)
        self.cuenta = Cuenta.objects.create(
            mesa=self.mesa,
            mozo_responsable=self.mozo,
        )
        self.categoria = Categoria.objects.create(nombre="Cancelaciones")
        self.producto = Producto.objects.create(
            nombre="Bebida para cancelar",
            precio=Decimal("1200.00"),
            categoria=self.categoria,
            sector_destino=self.barra,
        )
        self.pedido = Pedido.objects.create(
            mesa=self.mesa,
            cuenta=self.cuenta,
            mozo=self.mozo,
            creado_por=self.mozo,
        )
        self.detalle = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=4,
        )
        self.solicitar_url = reverse(
            "detalle-solicitar-cancelacion",
            args=[self.cuenta.pk, self.detalle.pk],
        )
        self.consumo_url = reverse("cuenta-consumo", args=[self.cuenta.pk])
        self.pendientes_url = reverse("cancelacion-pendiente-list")
        self.notificaciones_url = reverse("cancelacion-notificacion-list")
        self.notificaciones_leidas_url = reverse(
            "cancelacion-notificacion-marcar-leidas",
        )

    def solicitar(
        self,
        cantidad=1,
        motivo="El cliente cambió de opinión",
        clave_idempotencia=None,
    ):
        return self.client.post(
            self.solicitar_url,
            {
                "clave_idempotencia": clave_idempotencia or uuid4(),
                "cantidad": cantidad,
                "motivo": motivo,
            },
            format="json",
        )

    def resolver(self, solicitud_id, usuario, estado):
        self.client.force_authenticate(user=usuario)
        return self.client.post(
            reverse("cancelacion-resolver", args=[solicitud_id]),
            {"estado": estado},
            format="json",
        )

    def consultar_consumo(self):
        self.client.force_authenticate(user=self.mozo)
        return self.client.get(self.consumo_url)

    def test_solo_mozo_responsable_puede_solicitar_cancelacion(self):
        for usuario in [
            self.otro_mozo,
            self.barra_user,
            self.cocina_pizza,
            self.admin,
        ]:
            with self.subTest(rol=usuario.rol, usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                response = self.solicitar()
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=None)
        response = self.solicitar()
        self.assertIn(
            response.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )
        self.client.force_authenticate(user=self.mozo)
        response = self.solicitar()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            response.data["solicitante_nombre"],
            "María",
        )

        self.cuenta.mozo_responsable = None
        self.cuenta.save(update_fields=["mozo_responsable"])
        self.client.force_authenticate(user=self.mozo)
        unassigned = self.solicitar()
        self.assertEqual(unassigned.status_code, status.HTTP_403_FORBIDDEN)

    def test_cantidad_positiva_motivo_opcional_y_reserva_pendiente(self):
        self.client.force_authenticate(user=self.mozo)
        clave_idempotencia = uuid4()
        invalid = self.client.post(
            self.solicitar_url,
            {
                "clave_idempotencia": uuid4(),
                "cantidad": 0,
            },
            format="json",
        )
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)

        payload = {
            "clave_idempotencia": clave_idempotencia,
            "cantidad": 3,
        }
        pending = self.client.post(
            self.solicitar_url,
            payload,
            format="json",
        )
        self.assertEqual(pending.status_code, status.HTTP_201_CREATED)
        self.assertEqual(pending.data["motivo"], "")
        repeated = self.client.post(
            self.solicitar_url,
            payload,
            format="json",
        )
        self.assertEqual(repeated.status_code, status.HTTP_200_OK)
        self.assertEqual(repeated.data["id"], pending.data["id"])
        excessive = self.solicitar(
            cantidad=2,
            clave_idempotencia=uuid4(),
        )
        self.assertEqual(excessive.status_code, status.HTTP_400_BAD_REQUEST)

        response = self.consultar_consumo()
        detail = response.data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["cantidad"], 4)
        self.assertEqual(detail["cantidad_cancelada"], 0)
        self.assertEqual(detail["cantidad_vigente"], 4)
        self.assertEqual(detail["cantidad_pendiente"], 3)
        self.assertEqual(detail["cantidad_disponible_cancelacion"], 1)
        self.assertEqual(Decimal(detail["subtotal"]), Decimal("4800.00"))
        self.assertEqual(Decimal(response.data["total"]), Decimal("4800.00"))

    def test_repetir_misma_clave_devuelve_solicitud_existente_sin_reservar_dos_veces(self):
        self.client.force_authenticate(user=self.mozo)
        clave_idempotencia = uuid4()
        first = self.solicitar(
            cantidad=2,
            clave_idempotencia=clave_idempotencia,
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        repeated = self.solicitar(
            cantidad=2,
            clave_idempotencia=clave_idempotencia,
        )

        self.assertEqual(repeated.status_code, status.HTTP_200_OK)
        self.assertEqual(repeated.data["id"], first.data["id"])
        self.assertEqual(
            repeated.data["clave_idempotencia"],
            str(clave_idempotencia),
        )
        self.assertEqual(
            SolicitudCancelacionDetalle.objects.filter(
                clave_idempotencia=clave_idempotencia,
            ).count(),
            1,
        )
        consumption = self.consultar_consumo()
        detail = consumption.data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["cantidad_pendiente"], 2)
        self.assertEqual(detail["cantidad_disponible_cancelacion"], 2)

    def test_reutilizar_clave_con_datos_diferentes_devuelve_conflicto(self):
        self.client.force_authenticate(user=self.mozo)
        clave_idempotencia = uuid4()
        created = self.solicitar(
            cantidad=1,
            motivo="Motivo original",
            clave_idempotencia=clave_idempotencia,
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)

        for payload in [
            {
                "clave_idempotencia": clave_idempotencia,
                "cantidad": 2,
                "motivo": "Motivo original",
            },
            {
                "clave_idempotencia": clave_idempotencia,
                "cantidad": 1,
                "motivo": "Otro motivo",
            },
        ]:
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.solicitar_url,
                    payload,
                    format="json",
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_409_CONFLICT,
                )

        self.assertEqual(
            SolicitudCancelacionDetalle.objects.filter(
                clave_idempotencia=clave_idempotencia,
            ).count(),
            1,
        )

    def test_aceptacion_descuenta_snapshot_y_resolucion_repetida_no_repite(self):
        self.producto.precio = Decimal("2500.00")
        self.producto.save()
        self.client.force_authenticate(user=self.mozo)
        response = self.solicitar(cantidad=2)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        solicitud_id = response.data["id"]

        wrong_sector = self.resolver(
            solicitud_id,
            self.cocina_pizza,
            SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        self.assertEqual(wrong_sector.status_code, status.HTTP_403_FORBIDDEN)

        accepted = self.resolver(
            solicitud_id,
            self.barra_user,
            SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        self.assertEqual(accepted.status_code, status.HTTP_200_OK)
        self.assertEqual(accepted.data["estado"], "ACEPTADA")
        self.assertEqual(accepted.data["resuelto_por_id"], self.barra_user.pk)
        self.assertIsNotNone(accepted.data["fecha_resolucion"])

        self.client.force_authenticate(user=self.mozo)
        excessive = self.solicitar(cantidad=3)
        self.assertEqual(excessive.status_code, status.HTTP_400_BAD_REQUEST)

        repeated = self.resolver(
            solicitud_id,
            self.barra_user,
            SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        self.assertEqual(repeated.status_code, status.HTTP_404_NOT_FOUND)
        response = self.consultar_consumo()
        detail = response.data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["cantidad"], 4)
        self.assertEqual(detail["cantidad_cancelada"], 2)
        self.assertEqual(detail["cantidad_vigente"], 2)
        self.assertEqual(Decimal(detail["precio_unitario"]), Decimal("1200.00"))
        self.assertEqual(Decimal(detail["subtotal_original"]), Decimal("4800.00"))
        self.assertEqual(Decimal(detail["subtotal"]), Decimal("2400.00"))
        self.assertEqual(Decimal(response.data["total"]), Decimal("2400.00"))
        self.detalle.refresh_from_db()
        self.assertEqual(self.detalle.cantidad, 4)
        self.assertEqual(self.detalle.precio_unitario, Decimal("1200.00"))

    def test_nueva_resolucion_rechazada_se_rechaza_y_historico_se_conserva(self):
        self.client.force_authenticate(user=self.mozo)
        response = self.solicitar(cantidad=2)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        rejected = self.resolver(
            response.data["id"],
            self.barra_user,
            SolicitudCancelacionDetalle.Estado.RECHAZADA,
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        solicitud_historica = SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Registro histórico rechazado",
            estado=SolicitudCancelacionDetalle.Estado.RECHAZADA,
            resuelto_por=self.barra_user,
        )

        consumption = self.consultar_consumo()
        detail = consumption.data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["cantidad_cancelada"], 0)
        self.assertEqual(detail["cantidad_vigente"], 4)
        self.assertEqual(Decimal(consumption.data["total"]), Decimal("4800.00"))
        estados = {
            solicitud["estado"]
            for solicitud in detail["solicitudes_cancelacion"]
        }
        self.assertIn("PENDIENTE", estados)
        self.assertIn("RECHAZADA", estados)
        self.assertEqual(
            next(
                solicitud["id"]
                for solicitud in detail["solicitudes_cancelacion"]
                if solicitud["estado"] == "RECHAZADA"
            ),
            solicitud_historica.pk,
        )

    def test_barra_recibe_todos_los_sectores_y_mozos_solo_sus_solicitudes(self):
        self.client.force_authenticate(user=self.mozo)
        propia = self.solicitar()
        producto_pizza = Producto.objects.create(
            nombre="Pizza para notificar",
            precio=Decimal("2000.00"),
            categoria=self.categoria,
            sector_destino=self.pizza,
        )
        detalle_pizza = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=producto_pizza,
            cantidad=2,
        )
        pizza_request = self.client.post(
            reverse(
                "detalle-solicitar-cancelacion",
                args=[self.cuenta.pk, detalle_pizza.pk],
            ),
            {
                "clave_idempotencia": uuid4(),
                "cantidad": 1,
                "motivo": "Notificar a pizza",
            },
            format="json",
        )
        self.assertEqual(pizza_request.status_code, status.HTTP_201_CREATED)
        historica = SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Resultado visible en notificaciones",
            estado=SolicitudCancelacionDetalle.Estado.RECHAZADA,
            resuelto_por=self.barra_user,
        )

        otra_mesa = Mesa.objects.create(numero=92, zona=Mesa.Zona.SALON)
        otra_cuenta = Cuenta.objects.create(
            mesa=otra_mesa,
            mozo_responsable=self.otro_mozo,
        )
        otro_pedido = Pedido.objects.create(
            mesa=otra_mesa,
            cuenta=otra_cuenta,
            mozo=self.otro_mozo,
            creado_por=self.otro_mozo,
        )
        otro_detalle = DetallePedido.objects.create(
            pedido=otro_pedido,
            producto=self.producto,
            cantidad=2,
        )
        self.client.force_authenticate(user=self.otro_mozo)
        ajena = self.client.post(
            reverse(
                "detalle-solicitar-cancelacion",
                args=[otra_cuenta.pk, otro_detalle.pk],
            ),
            {
                "clave_idempotencia": uuid4(),
                "cantidad": 1,
                "motivo": "Solicitud de otra persona",
            },
            format="json",
        )
        self.assertEqual(ajena.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.mozo)
        propias = self.client.get(self.notificaciones_url)
        self.assertEqual(propias.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["id"] for item in propias.data},
            {propia.data["id"], pizza_request.data["id"], historica.pk},
        )
        self.assertTrue(
            all(item["solicitante_id"] == self.mozo.pk for item in propias.data),
        )
        self.assertTrue(
            all(item["fecha_solicitud"] for item in propias.data),
        )
        self.assertTrue(
            all(item["motivo"] for item in propias.data),
        )
        self.assertTrue(all(not item["leido"] for item in propias.data))

        self.client.force_authenticate(user=self.barra_user)
        barra = self.client.get(self.notificaciones_url)
        self.assertEqual(barra.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["id"] for item in barra.data},
            {
                propia.data["id"],
                pizza_request.data["id"],
                ajena.data["id"],
                historica.pk,
            },
        )
        self.assertIn(
            "RECHAZADA",
            {
                item["estado"]
                for item in barra.data
                if item["id"] == historica.pk
            },
        )
        self.assertTrue(
            all(item["zona"] == "Salón" for item in barra.data),
        )
        self.assertTrue(all(not item["leido"] for item in barra.data))

        for usuario in [self.cocina_pizza, self.cocina_platos]:
            with self.subTest(rol=usuario.rol, sector=usuario.sector.nombre):
                self.client.force_authenticate(user=usuario)
                response = self.client.get(self.notificaciones_url)
                self.assertEqual(
                    response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        self.client.force_authenticate(user=self.otro_mozo)
        otra_respuesta = self.client.get(self.notificaciones_url)
        self.assertEqual(otra_respuesta.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["id"] for item in otra_respuesta.data},
            {ajena.data["id"]},
        )

        self.client.force_authenticate(user=self.admin)
        admin_response = self.client.get(self.notificaciones_url)
        self.assertEqual(admin_response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=None)
        response = self.client.get(self.notificaciones_url)
        self.assertIn(
            response.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )

    def test_mozo_marca_solo_sus_notificaciones_sin_modificar_solicitudes(self):
        self.client.force_authenticate(user=self.mozo)
        propia = self.solicitar()

        otra_mesa = Mesa.objects.create(numero=94, zona=Mesa.Zona.SALON)
        otra_cuenta = Cuenta.objects.create(
            mesa=otra_mesa,
            mozo_responsable=self.otro_mozo,
        )
        otro_pedido = Pedido.objects.create(
            mesa=otra_mesa,
            cuenta=otra_cuenta,
            mozo=self.otro_mozo,
            creado_por=self.otro_mozo,
        )
        otro_detalle = DetallePedido.objects.create(
            pedido=otro_pedido,
            producto=self.producto,
            cantidad=2,
        )
        self.client.force_authenticate(user=self.otro_mozo)
        ajena = self.client.post(
            reverse(
                "detalle-solicitar-cancelacion",
                args=[otra_cuenta.pk, otro_detalle.pk],
            ),
            {
                "clave_idempotencia": uuid4(),
                "cantidad": 1,
                "motivo": "Solicitud ajena",
            },
            format="json",
        )
        self.assertEqual(ajena.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.mozo)
        visible = self.client.get(self.notificaciones_url)
        self.assertEqual({item["id"] for item in visible.data}, {propia.data["id"]})
        self.assertFalse(visible.data[0]["leido"])
        marked = self.client.post(
            self.notificaciones_leidas_url,
            format="json",
        )
        self.assertEqual(marked.status_code, status.HTTP_200_OK)
        self.assertEqual(marked.data, {"actualizadas": 1})

        visible = self.client.get(self.notificaciones_url)
        self.assertEqual(len(visible.data), 1)
        self.assertTrue(visible.data[0]["leido"])
        own_read = LecturaNotificacionCancelacion.objects.get(
            solicitud_id=propia.data["id"],
            usuario=self.mozo,
        )
        self.assertIsNotNone(own_read.leido_en)
        self.assertFalse(
            LecturaNotificacionCancelacion.objects.filter(
                solicitud_id=ajena.data["id"],
                usuario=self.mozo,
            ).exists(),
        )
        solicitud_propia = SolicitudCancelacionDetalle.objects.get(
            pk=propia.data["id"],
        )
        self.assertEqual(
            solicitud_propia.estado,
            SolicitudCancelacionDetalle.Estado.PENDIENTE,
        )

        self.client.force_authenticate(user=self.otro_mozo)
        own_for_other = self.client.get(self.notificaciones_url)
        self.assertEqual(len(own_for_other.data), 1)
        self.assertEqual(own_for_other.data[0]["id"], ajena.data["id"])
        self.assertFalse(own_for_other.data[0]["leido"])

        self.client.force_authenticate(user=self.barra_user)
        barra_view = self.client.get(self.notificaciones_url)
        own_as_barra = next(
            item for item in barra_view.data if item["id"] == propia.data["id"]
        )
        self.assertFalse(own_as_barra["leido"])

    def test_barra_marca_solo_notificaciones_que_puede_consultar(self):
        self.client.force_authenticate(user=self.mozo)
        visible_request = self.solicitar()
        closed_mesa = Mesa.objects.create(
            numero=95,
            zona=Mesa.Zona.SALON,
        )
        closed_account = Cuenta.objects.create(
            mesa=closed_mesa,
            mozo_responsable=self.otro_mozo,
        )
        closed_order = Pedido.objects.create(
            mesa=closed_mesa,
            cuenta=closed_account,
            mozo=self.otro_mozo,
            creado_por=self.otro_mozo,
        )
        closed_detail = DetallePedido.objects.create(
            pedido=closed_order,
            producto=self.producto,
            cantidad=2,
        )
        self.client.force_authenticate(user=self.otro_mozo)
        closed_request = self.client.post(
            reverse(
                "detalle-solicitar-cancelacion",
                args=[closed_account.pk, closed_detail.pk],
            ),
            {
                "clave_idempotencia": uuid4(),
                "cantidad": 1,
                "motivo": "Solicitud de otra cuenta",
            },
            format="json",
        )
        self.assertEqual(closed_request.status_code, status.HTTP_201_CREATED)
        closed_account.cerrar()

        self.client.force_authenticate(user=self.barra_user)
        before = self.client.get(self.notificaciones_url)
        self.assertEqual(
            {item["id"] for item in before.data},
            {visible_request.data["id"]},
        )
        marked = self.client.post(
            self.notificaciones_leidas_url,
            format="json",
        )
        self.assertEqual(marked.status_code, status.HTTP_200_OK)
        self.assertEqual(marked.data, {"actualizadas": 1})

        after = self.client.get(self.notificaciones_url)
        self.assertEqual(len(after.data), 1)
        self.assertTrue(after.data[0]["leido"])
        self.assertTrue(
            LecturaNotificacionCancelacion.objects.filter(
                solicitud_id=visible_request.data["id"],
                usuario=self.barra_user,
            ).exists(),
        )
        self.assertFalse(
            LecturaNotificacionCancelacion.objects.filter(
                solicitud_id=closed_request.data["id"],
                usuario=self.barra_user,
            ).exists(),
        )
        visible_request_db = SolicitudCancelacionDetalle.objects.get(
            pk=visible_request.data["id"],
        )
        closed_request_db = SolicitudCancelacionDetalle.objects.get(
            pk=closed_request.data["id"],
        )
        self.assertEqual(
            visible_request_db.estado,
            SolicitudCancelacionDetalle.Estado.PENDIENTE,
        )
        self.assertEqual(
            closed_request_db.estado,
            SolicitudCancelacionDetalle.Estado.PENDIENTE,
        )

    def test_solo_mozo_y_barra_autorizada_pueden_marcar_notificaciones(self):
        for usuario in [self.cocina_pizza, self.cocina_platos, self.admin, None]:
            with self.subTest(usuario=usuario):
                self.client.force_authenticate(user=usuario)
                response = self.client.post(
                    self.notificaciones_leidas_url,
                    format="json",
                )
                self.assertIn(
                    response.status_code,
                    {
                        status.HTTP_401_UNAUTHORIZED,
                        status.HTTP_403_FORBIDDEN,
                    },
                )

        barra_sin_sector = User.objects.create_user(
            username="cancelacion_barra_sin_sector_lectura",
            rol=User.Rol.BARRA,
        )
        barra_sector_incorrecto = User.objects.create_user(
            username="cancelacion_barra_sector_incorrecto_lectura",
            rol=User.Rol.BARRA,
            sector=self.pizza,
        )
        for usuario in [barra_sin_sector, barra_sector_incorrecto]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                response = self.client.post(
                    self.notificaciones_leidas_url,
                    format="json",
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

    def test_mozo_ve_resultado_historico_solo_de_sus_solicitudes(self):
        historica = SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Historial propio",
            estado=SolicitudCancelacionDetalle.Estado.RECHAZADA,
            resuelto_por=self.barra_user,
        )
        otra_mesa = Mesa.objects.create(numero=93, zona=Mesa.Zona.VEREDA_A)
        otra_cuenta = Cuenta.objects.create(
            mesa=otra_mesa,
            mozo_responsable=self.otro_mozo,
        )
        otro_pedido = Pedido.objects.create(
            mesa=otra_mesa,
            cuenta=otra_cuenta,
            mozo=self.otro_mozo,
            creado_por=self.otro_mozo,
        )
        otro_detalle = DetallePedido.objects.create(
            pedido=otro_pedido,
            producto=self.producto,
            cantidad=2,
        )
        solicitud_ajena = SolicitudCancelacionDetalle.objects.create(
            detalle=otro_detalle,
            solicitante=self.otro_mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Historial privado",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
            resuelto_por=self.barra_user,
        )

        self.client.force_authenticate(user=self.mozo)
        response = self.client.get(self.notificaciones_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], historica.pk)
        self.assertEqual(response.data[0]["estado"], "RECHAZADA")
        self.assertNotEqual(response.data[0]["id"], solicitud_ajena.pk)

    def test_barra_ve_y_acepta_pendientes_de_todos_los_sectores(self):
        producto_pizza = Producto.objects.create(
            nombre="Pizza para cancelar",
            precio=Decimal("1800.00"),
            categoria=self.categoria,
            sector_destino=self.pizza,
        )
        detalle_pizza = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=producto_pizza,
            cantidad=2,
        )
        producto_platos = Producto.objects.create(
            nombre="Plato para cancelar",
            precio=Decimal("2400.00"),
            categoria=self.categoria,
            sector_destino=self.platos,
        )
        detalle_platos = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=producto_platos,
            cantidad=2,
        )
        self.client.force_authenticate(user=self.mozo)
        solicitudes = [self.solicitar()]
        for detalle in [detalle_pizza, detalle_platos]:
            response = self.client.post(
                reverse(
                    "detalle-solicitar-cancelacion",
                    args=[self.cuenta.pk, detalle.pk],
                ),
                {
                    "clave_idempotencia": uuid4(),
                    "cantidad": 1,
                    "motivo": "Pedido equivocado",
                },
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            solicitudes.append(response)

        for solicitud in solicitudes:
            for usuario in [self.cocina_pizza, self.cocina_platos]:
                with self.subTest(
                    sector=usuario.sector.nombre,
                    solicitud=solicitud.data["id"],
                ):
                    respuesta = self.resolver(
                        solicitud.data["id"],
                        usuario,
                        SolicitudCancelacionDetalle.Estado.ACEPTADA,
                    )
                    self.assertEqual(
                        respuesta.status_code,
                        status.HTTP_403_FORBIDDEN,
                    )

        self.client.force_authenticate(user=self.barra_user)
        barra_items = self.client.get(self.pendientes_url)
        self.assertEqual(barra_items.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["producto_nombre"] for item in barra_items.data},
            {
                "Bebida para cancelar",
                "Pizza para cancelar",
                "Plato para cancelar",
            },
        )

        for usuario in [self.cocina_pizza, self.cocina_platos, self.mozo, self.admin]:
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)
                response = self.client.get(self.pendientes_url)
                self.assertEqual(
                    response.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        for solicitud in solicitudes:
            accepted = self.resolver(
                solicitud.data["id"],
                self.barra_user,
                SolicitudCancelacionDetalle.Estado.ACEPTADA,
            )
            self.assertEqual(accepted.status_code, status.HTTP_200_OK)
            self.assertEqual(accepted.data["estado"], "ACEPTADA")
            self.assertEqual(
                accepted.data["resuelto_por_id"],
                self.barra_user.pk,
            )

    def test_barra_sin_sector_o_con_sector_incorrecto_no_puede_revisar(self):
        self.client.force_authenticate(user=self.mozo)
        pending = self.solicitar()
        self.assertEqual(pending.status_code, status.HTTP_201_CREATED)

        barra_sin_sector = User.objects.create_user(
            username="cancelacion_barra_sin_sector",
            rol=User.Rol.BARRA,
        )
        barra_otro_sector = User.objects.create_user(
            username="cancelacion_barra_otro_sector",
            rol=User.Rol.BARRA,
            sector=self.pizza,
        )

        for usuario in [barra_sin_sector, barra_otro_sector]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                pending_list = self.client.get(self.pendientes_url)
                self.assertEqual(
                    pending_list.status_code,
                    status.HTTP_403_FORBIDDEN,
                )
                resolution = self.client.post(
                    reverse("cancelacion-resolver", args=[pending.data["id"]]),
                    {"estado": SolicitudCancelacionDetalle.Estado.ACEPTADA},
                    format="json",
                )
                self.assertEqual(
                    resolution.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        solicitud = SolicitudCancelacionDetalle.objects.get(pk=pending.data["id"])
        self.assertEqual(
            solicitud.estado,
            SolicitudCancelacionDetalle.Estado.PENDIENTE,
        )
        self.assertIsNone(solicitud.resuelto_por_id)

    def test_cuenta_cerrada_no_admite_solicitud_ni_resolucion_y_nueva_cuenta_aislada(self):
        self.client.force_authenticate(user=self.mozo)
        pending = self.solicitar(cantidad=1)
        self.assertEqual(pending.status_code, status.HTTP_201_CREATED)
        solicitud_id = pending.data["id"]

        self.cuenta.cerrar()
        rejected_request = self.solicitar(cantidad=1)
        self.assertEqual(rejected_request.status_code, status.HTTP_404_NOT_FOUND)
        rejected_resolution = self.resolver(
            solicitud_id,
            self.barra_user,
            SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )
        self.assertEqual(
            rejected_resolution.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        nueva_cuenta = Cuenta.objects.create(
            mesa=self.mesa,
            mozo_responsable=self.otro_mozo,
        )
        nuevo_pedido = Pedido.objects.create(
            mesa=self.mesa,
            cuenta=nueva_cuenta,
            mozo=self.otro_mozo,
            creado_por=self.otro_mozo,
        )
        DetallePedido.objects.create(
            pedido=nuevo_pedido,
            producto=self.producto,
            cantidad=2,
        )
        self.client.force_authenticate(user=self.otro_mozo)
        mismatched_detail_url = reverse(
            "detalle-solicitar-cancelacion",
            args=[nueva_cuenta.pk, self.detalle.pk],
        )
        mismatched_detail = self.client.post(
            mismatched_detail_url,
            {
                "clave_idempotencia": uuid4(),
                "cantidad": 1,
                "motivo": "Detalle de otra cuenta",
            },
            format="json",
        )
        self.assertEqual(
            mismatched_detail.status_code,
            status.HTTP_404_NOT_FOUND,
        )
        response = self.client.get(
            reverse("cuenta-consumo", args=[nueva_cuenta.pk]),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        detail = response.data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["cantidad_cancelada"], 0)
        self.assertEqual(detail["solicitudes_cancelacion"], [])
        self.assertEqual(Decimal(response.data["total"]), Decimal("2400.00"))
    def test_estado_entrega_se_separa_por_origen_y_leer_aviso_no_lo_cambia(self):
        productos_por_sector = {}
        for indice, sector in enumerate([self.pizza, self.platos], start=1):
            producto = Producto.objects.create(
                nombre=f"Producto de cocina {indice}",
                precio=Decimal("800.00"),
                categoria=self.categoria,
                sector_destino=sector,
            )
            DetallePedido.objects.create(
                pedido=self.pedido,
                producto=producto,
                cantidad=2,
            )
            productos_por_sector[sector.nombre] = producto

        self.client.force_authenticate(user=self.mozo)
        initial = self.consultar_consumo()
        self.assertEqual(initial.status_code, status.HTTP_200_OK)
        self.assertTrue(
            all(
                detail["estado_entrega"] == "PENDIENTE"
                and detail["puede_solicitar_cancelacion"]
                for order in initial.data["pedidos"]
                for detail in order["detalles"]
            )
        )

        barra_aviso = AvisoRetiro.objects.create(
            pedido=self.pedido,
            origen=AvisoRetiro.Origen.BARRA,
            destinatario=self.mozo,
            mensaje="Barra lista",
        )
        consumo = self.consultar_consumo()
        detalles = {
            detail["producto"]: detail
            for order in consumo.data["pedidos"]
            for detail in order["detalles"]
        }
        self.assertEqual(detalles[self.producto.pk]["estado_entrega"], "RETIRO_HABILITADO")
        self.assertFalse(
            detalles[self.producto.pk]["puede_solicitar_cancelacion"],
        )
        self.assertEqual(
            detalles[self.producto.pk]["cantidad_disponible_cancelacion"],
            0,
        )
        for sector in [self.pizza, self.platos]:
            detail = detalles[productos_por_sector[sector.nombre].pk]
            self.assertEqual(detail["estado_entrega"], "PENDIENTE")
            self.assertTrue(detail["puede_solicitar_cancelacion"])

        avisos = self.client.get(reverse("aviso-retiro-list"))
        self.assertEqual(avisos.status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post(
                reverse("aviso-retiro-marcar-leido", args=[barra_aviso.pk]),
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )
        details_after_read = {
            detail["producto"]: detail["estado_entrega"]
            for detail in self.consultar_consumo().data["pedidos"][0]["detalles"]
        }
        self.assertEqual(
            details_after_read[self.producto.pk],
            "RETIRO_HABILITADO",
        )

        AvisoRetiro.objects.create(
            pedido=self.pedido,
            origen=AvisoRetiro.Origen.COCINA,
            destinatario=self.mozo,
            mensaje="Cocina lista",
        )
        consumo = self.consultar_consumo()
        detalles = {
            detail["producto"]: detail
            for order in consumo.data["pedidos"]
            for detail in order["detalles"]
        }
        for sector in [self.pizza, self.platos]:
            detail = detalles[productos_por_sector[sector.nombre].pk]
            self.assertEqual(detail["estado_entrega"], "RETIRO_HABILITADO")
            self.assertFalse(detail["puede_solicitar_cancelacion"])

    def test_aviso_historico_sin_origen_no_atribuye_entrega(self):
        AvisoRetiro.objects.create(
            pedido=self.pedido,
            origen=None,
            destinatario=self.mozo,
            mensaje="Salón · Mesa histórica",
        )

        response = self.consultar_consumo()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        detail = response.data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["estado_entrega"], "PENDIENTE")
        self.assertTrue(detail["puede_solicitar_cancelacion"])

    def test_producto_entregado_rechaza_nuevas_cancelaciones_y_reintenta_idempotente(self):
        self.client.force_authenticate(user=self.mozo)
        key = uuid4()
        created = self.solicitar(cantidad=1, clave_idempotencia=key)
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        AvisoRetiro.objects.create(
            pedido=self.pedido,
            origen=AvisoRetiro.Origen.BARRA,
            destinatario=self.mozo,
            mensaje="Barra lista",
        )

        repeated = self.solicitar(cantidad=1, clave_idempotencia=key)
        rejected = self.solicitar(cantidad=1, clave_idempotencia=uuid4())

        self.assertEqual(repeated.status_code, status.HTTP_200_OK)
        self.assertEqual(repeated.data["id"], created.data["id"])
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            SolicitudCancelacionDetalle.objects.filter(
                detalle=self.detalle,
            ).count(),
            1,
        )
        detail = self.consultar_consumo().data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["estado_entrega"], "RETIRO_HABILITADO")
        self.assertEqual(detail["cantidad_pendiente"], 1)
        self.assertEqual(detail["cantidad_disponible_cancelacion"], 0)

    def test_producto_totalmente_cancelado_conserva_historial_y_no_parece_pendiente(self):
        self.detalle.cantidad = 4
        self.detalle.save(update_fields=["cantidad"])
        SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=4,
            motivo="Cancelación total",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
            resuelto_por=self.barra_user,
        )

        response = self.consultar_consumo()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        detail = response.data["pedidos"][0]["detalles"][0]
        self.assertEqual(detail["estado_entrega"], "CANCELADO")
        self.assertFalse(detail["puede_solicitar_cancelacion"])
        self.assertEqual(detail["cantidad_vigente"], 0)
        self.assertEqual(Decimal(detail["subtotal"]), Decimal("0.00"))
        self.assertEqual(Decimal(response.data["total"]), Decimal("0.00"))
        self.assertEqual(len(detail["solicitudes_cancelacion"]), 1)

    def test_solicitudes_pendientes_se_ordenan_de_mas_antigua_a_mas_nueva(self):
        self.client.force_authenticate(user=self.mozo)
        created = [
            self.solicitar(cantidad=1, clave_idempotencia=uuid4())
            for _ in range(3)
        ]
        self.assertTrue(
            all(response.status_code == status.HTTP_201_CREATED for response in created)
        )
        base = timezone.now()
        for response, seconds in zip(created, [20, 0, 10]):
            SolicitudCancelacionDetalle.objects.filter(
                pk=response.data["id"],
            ).update(fecha_solicitud=base + timedelta(seconds=seconds))

        self.client.force_authenticate(user=self.barra_user)
        pending = self.client.get(self.pendientes_url)

        self.assertEqual(pending.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [request["id"] for request in pending.data],
            [created[1].data["id"], created[2].data["id"], created[0].data["id"]],
        )


class AvisoCancelacionConcurrenteTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_cancelacion_que_compite_con_aviso_espera_y_luego_se_rechaza(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        mozo = User.objects.create_user(
            username="mozo_concurrente",
            password="clave-segura",
            rol=User.Rol.MOZO,
            sector=salon,
        )
        usuario_barra = User.objects.create_user(
            username="barra_concurrente",
            password="clave-segura",
            rol=User.Rol.BARRA,
            sector=barra,
        )
        mesa = Mesa.objects.create(numero=120)
        cuenta = Cuenta.objects.create(
            mesa=mesa,
            mozo_responsable=mozo,
        )
        categoria = Categoria.objects.create(nombre="Concurrentes")
        producto = Producto.objects.create(
            nombre="Bebida concurrente",
            precio=Decimal("100.00"),
            categoria=categoria,
            sector_destino=barra,
        )
        pedido = Pedido.objects.create(mesa=mesa, cuenta=cuenta, mozo=mozo)
        detalle = DetallePedido.objects.create(
            pedido=pedido,
            producto=producto,
            cantidad=1,
        )
        lock_acquired = Event()
        request_started = Event()
        release_lock = Event()
        thread_errors = []
        request_result = []
        idempotency_key = uuid4()

        def emitir_aviso():
            close_old_connections()
            try:
                with transaction.atomic():
                    Cuenta.objects.select_for_update().get(pk=cuenta.pk)
                    pedido_bloqueado = Pedido.objects.select_for_update().get(
                        pk=pedido.pk,
                    )
                    lock_acquired.set()
                    if not release_lock.wait(timeout=5):
                        raise TimeoutError("No se liberó el bloqueo de la cuenta.")
                    pedido_bloqueado.crear_aviso_retiro(
                        AvisoRetiro.Origen.BARRA,
                        User.objects.get(pk=usuario_barra.pk),
                    )
            except Exception as error:
                thread_errors.append(error)
            finally:
                close_old_connections()

        def solicitar_cancelacion():
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=mozo.pk))
                request_started.set()
                request_result.append(
                    client.post(
                        reverse(
                            "detalle-solicitar-cancelacion",
                            args=[cuenta.pk, detalle.pk],
                        ),
                        {
                            "clave_idempotencia": idempotency_key,
                            "cantidad": 1,
                            "motivo": "Cancelación concurrente",
                        },
                        format="json",
                    ),
                )
            except Exception as error:
                thread_errors.append(error)
            finally:
                close_old_connections()

        notice_thread = Thread(target=emitir_aviso)
        request_thread = Thread(target=solicitar_cancelacion)
        notice_thread.start()
        self.assertTrue(lock_acquired.wait(timeout=5))
        request_thread.start()
        try:
            self.assertTrue(request_started.wait(timeout=5))
            time.sleep(0.2)
        finally:
            release_lock.set()

        notice_thread.join(timeout=10)
        request_thread.join(timeout=10)
        self.assertFalse(notice_thread.is_alive())
        self.assertFalse(request_thread.is_alive())
        self.assertEqual(thread_errors, [])
        self.assertEqual(len(request_result), 1)
        self.assertEqual(request_result[0].status_code, 400)
        self.assertTrue(
            AvisoRetiro.objects.filter(
                pedido=pedido,
                origen=AvisoRetiro.Origen.BARRA,
            ).exists(),
        )
        self.assertFalse(
            SolicitudCancelacionDetalle.objects.filter(
                clave_idempotencia=idempotency_key,
            ).exists(),
        )


def abrir_turno_de_prueba(sector_barra, tipo=None):
    usuario = User.objects.create_user(
        username=f"turno_helper_{uuid4().hex[:8]}",
        password=uuid4().hex,
        rol=User.Rol.BARRA,
        sector=sector_barra,
    )
    return Turno.objects.create(
        tipo_turno=tipo or Turno.Tipo.TURNO_2,
        abierto_por=usuario,
        importe_inicial_caja=Decimal("0.00"),
        clave_idempotencia=uuid4(),
    )


class CobrarCuentaAPITests(APITestCase):
    def setUp(self):
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.mozo = User.objects.create_user(
            username="cobro_mozo",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.otro_mozo = User.objects.create_user(
            username="cobro_otro_mozo",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.usuario_barra = User.objects.create_user(
            username="cobro_barra",
            password="test-password",
            rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.mesa = Mesa.objects.create(numero=130)
        self.cuenta = Cuenta.objects.create(
            mesa=self.mesa,
            mozo_responsable=self.mozo,
        )
        self.categoria = Categoria.objects.create(nombre="Cobros")
        self.producto = Producto.objects.create(
            nombre="Producto de cobro",
            precio=Decimal("1200.00"),
            categoria=self.categoria,
            sector_destino=self.barra,
        )
        self.pedido = Pedido.objects.create(
            mesa=self.mesa,
            cuenta=self.cuenta,
            mozo=self.mozo,
            creado_por=self.mozo,
        )
        self.detalle = DetallePedido.objects.create(
            pedido=self.pedido,
            producto=self.producto,
            cantidad=1,
        )
        preparar_pedido_para_cierre(self.pedido)
        self.turno = abrir_turno_de_prueba(self.barra)
        self.url = reverse("cuenta-cobrar", args=[self.cuenta.pk])

    def cerrar_turno(self):
        Turno.objects.filter(pk=self.turno.pk).update(
            estado=Turno.Estado.CERRADO,
            fecha_cierre=timezone.now() + timedelta(seconds=1),
            cerrado_por=self.usuario_barra,
        )

    def pagar(self, *, total="1200.00", importes=None, clave=None, extra=None):
        self.client.force_authenticate(user=self.mozo)
        datos = {
            "clave_idempotencia": clave or uuid4(),
            "total_esperado": total,
            "importes": importes if importes is not None else [
                {"medio": "EFECTIVO", "importe": "1200.00"},
            ],
        }
        datos.update(extra or {})
        return self.client.post(self.url, datos, format="json")

    def test_cobro_nuevo_se_asocia_al_turno_abierto(self):
        response = self.pagar()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["turno"], self.turno.pk)
        self.assertEqual(
            CobroCuenta.objects.get(cuenta=self.cuenta).turno,
            self.turno,
        )

    def test_cobro_combinado_con_turno_registra_importes_por_medio(self):
        response = self.pagar(
            importes=[
                {"medio": "EFECTIVO", "importe": "500.00"},
                {"medio": "TRANSFERENCIA", "importe": "400.00"},
                {"medio": "TARJETA", "importe": "300.00"},
            ],
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        cobro = CobroCuenta.objects.get(cuenta=self.cuenta)
        self.assertEqual(cobro.turno, self.turno)
        self.assertEqual(
            dict(cobro.importes.values_list("medio", "importe")),
            {
                "EFECTIVO": Decimal("500.00"),
                "TRANSFERENCIA": Decimal("400.00"),
                "TARJETA": Decimal("300.00"),
            },
        )

    def test_sin_turno_abierto_rechaza_sin_crear_nada(self):
        Turno.objects.all().delete()

        response = self.pagar()

        self.assert_cobro_rechazado(
            response,
            "No hay un turno abierto. Solicitá a Barra que abra el turno "
            "antes de cobrar.",
        )

    def test_turno_cerrado_no_sirve_para_un_cobro_nuevo(self):
        self.cerrar_turno()

        response = self.pagar()

        self.assert_cobro_rechazado(response, "No hay un turno abierto")

    def test_reintento_idempotente_funciona_con_turno_cerrado(self):
        clave = uuid4()
        primero = self.pagar(clave=clave)
        self.assertEqual(primero.status_code, status.HTTP_201_CREATED)
        self.cerrar_turno()

        reintento = self.pagar(clave=clave)

        self.assertEqual(reintento.status_code, status.HTTP_200_OK)
        self.assertEqual(reintento.data["id"], primero.data["id"])
        self.assertEqual(reintento.data["turno"], self.turno.pk)
        self.assertEqual(CobroCuenta.objects.count(), 1)

    def test_cliente_no_puede_elegir_el_turno(self):
        otro = Turno.objects.create(
            tipo_turno=Turno.Tipo.TURNO_1,
            abierto_por=self.usuario_barra,
            importe_inicial_caja=Decimal("0.00"),
            clave_idempotencia=uuid4(),
            estado=Turno.Estado.CERRADO,
            fecha_apertura=timezone.now() - timedelta(hours=5),
            fecha_cierre=timezone.now() - timedelta(hours=1),
            cerrado_por=self.usuario_barra,
        )

        response = self.pagar(extra={"turno": otro.pk})

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["turno"], self.turno.pk)
        self.assertEqual(
            CobroCuenta.objects.get(cuenta=self.cuenta).turno,
            self.turno,
        )

    def test_validaciones_previas_tienen_prioridad_sobre_el_turno(self):
        Turno.objects.all().delete()

        response = self.pagar(
            importes=[{"medio": "EFECTIVO", "importe": "1.00"}],
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(CobroCuenta.objects.exists())

    def test_cobro_historico_sin_turno_sigue_siendo_valido(self):
        mesa = Mesa.objects.create(numero=199)
        cuenta = Cuenta.objects.create(
            mesa=mesa,
            mozo_responsable=self.mozo,
            estado=Cuenta.Estado.CERRADA,
        )
        historico = CobroCuenta.objects.create(
            cuenta=cuenta,
            mozo=self.mozo,
            total_cobrado=Decimal("0.00"),
            total_esperado=Decimal("0.00"),
            clave_idempotencia=uuid4(),
        )

        response = self.pagar()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        historico.refresh_from_db()
        self.assertIsNone(historico.turno)
        self.assertEqual(CobroCuenta.objects.filter(turno__isnull=True).count(), 1)

    def test_cobro_con_un_medio_conserva_historial_y_cierra(self):
        response = self.pagar()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["cuenta"], self.cuenta.pk)
        self.assertEqual(response.data["total_cobrado"], "1200.00")
        self.assertEqual(len(response.data["importes"]), 1)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.CERRADA)
        self.assertEqual(self.cuenta.pedidos.count(), 1)
        cobro = CobroCuenta.objects.get(cuenta=self.cuenta)
        self.assertEqual(cobro.mozo, self.mozo)
        self.assertEqual(cobro.total_cobrado, Decimal("1200.00"))
        self.assertEqual(
            list(cobro.importes.values_list("medio", "importe")),
            [("EFECTIVO", Decimal("1200.00"))],
        )

    def test_cobro_combinado_con_productos_listos_y_retiro_habilitado(self):
        response = self.pagar(
            importes=[
                {"medio": "EFECTIVO", "importe": "500.00"},
                {"medio": "TRANSFERENCIA", "importe": "400.00"},
                {"medio": "TARJETA", "importe": "300.00"},
            ],
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            CobroCuenta.objects.get(cuenta=self.cuenta).importes.count(),
            3,
        )

    def assert_cobro_rechazado(self, response, texto=None):
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        if texto:
            self.assertIn(texto, str(response.data["detail"]))
        self.assertFalse(CobroCuenta.objects.exists())
        self.assertFalse(ImportePagoCuenta.objects.exists())
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.ABIERTA)
        self.assertIsNone(self.cuenta.fecha_cierre)

    def crear_pedido_adicional(self, producto=None, cantidad=1):
        pedido = Pedido.objects.create(
            mesa=self.mesa,
            cuenta=self.cuenta,
            mozo=self.mozo,
            creado_por=self.mozo,
        )
        detalle = DetallePedido.objects.create(
            pedido=pedido,
            producto=producto or self.producto,
            cantidad=cantidad,
        )
        return pedido, detalle

    def crear_producto_cocina(self, nombre="Pizza", precio="800.00"):
        pizza = Sector.objects.get_or_create(nombre=Sector.Nombre.PIZZA)[0]
        return Producto.objects.create(
            nombre=nombre,
            precio=Decimal(precio),
            categoria=self.categoria,
            sector_destino=pizza,
        )

    def test_producto_pendiente_impide_cobrar_y_cerrar(self):
        preparar_pedido_para_cierre(
            self.pedido,
            estado=PreparacionPedidoSector.Estado.PENDIENTE,
            habilitar_retiro=False,
        )

        response = self.pagar()

        self.assert_cobro_rechazado(response, "pendiente de preparación")

    def test_producto_en_preparacion_impide_cobrar_y_cerrar(self):
        preparar_pedido_para_cierre(
            self.pedido,
            estado=PreparacionPedidoSector.Estado.EN_PREPARACION,
            habilitar_retiro=False,
        )

        response = self.pagar()

        self.assert_cobro_rechazado(response, "en preparación")

    def test_producto_listo_sin_retiro_habilitado_impide_cobrar_y_cerrar(self):
        AvisoRetiro.objects.filter(pedido=self.pedido).delete()

        response = self.pagar()

        self.assert_cobro_rechazado(response, "sin retiro habilitado")

    def test_producto_en_preparacion_con_retiro_habilitado_impide_cobrar(self):
        PreparacionPedidoSector.objects.filter(pedido=self.pedido).update(
            estado=PreparacionPedidoSector.Estado.EN_PREPARACION,
        )

        response = self.pagar()

        self.assert_cobro_rechazado(response, "en preparación")

    def test_preparacion_inexistente_se_considera_pendiente(self):
        PreparacionPedidoSector.objects.filter(pedido=self.pedido).delete()

        response = self.pagar()

        self.assert_cobro_rechazado(response, "pendiente de preparación")

    def test_aviso_historico_sin_origen_no_habilita_retiro(self):
        AvisoRetiro.objects.filter(pedido=self.pedido).update(origen=None)

        response = self.pagar()

        self.assert_cobro_rechazado(response, "sin retiro habilitado")

    def test_producto_de_cocina_se_habilita_solo_con_retiro_confirmado_por_barra(self):
        pizza = self.crear_producto_cocina()
        pedido, _ = self.crear_pedido_adicional(pizza)
        total = "2000.00"
        importes = [{"medio": "EFECTIVO", "importe": total}]

        preparar_pedido_para_cierre(
            pedido,
            estado=PreparacionPedidoSector.Estado.PENDIENTE,
            habilitar_retiro=False,
        )
        self.assert_cobro_rechazado(
            self.pagar(total=total, importes=importes),
            "sin retiro habilitado",
        )

        # Cocina no usa pantalla: Barra confirma el retiro y eso alcanza.
        AvisoRetiro.objects.create(
            pedido=pedido,
            origen=AvisoRetiro.Origen.COCINA,
            destinatario=self.mozo,
            generado_por=self.usuario_barra,
            mensaje="Cocina lista",
        )
        self.assertEqual(
            PreparacionPedidoSector.objects.get(
                pedido=pedido,
                sector__nombre=Sector.Nombre.PIZZA,
            ).estado,
            PreparacionPedidoSector.Estado.PENDIENTE,
        )
        response = self.pagar(total=total, importes=importes)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(AvisoRetiro.objects.filter(pedido=pedido).count(), 1)

    def test_pedido_mixto_valida_cada_origen_de_forma_independiente(self):
        pizza = self.crear_producto_cocina()
        pedido, _ = self.crear_pedido_adicional(pizza)
        PreparacionPedidoSector.objects.update_or_create(
            pedido=pedido,
            sector=pizza.sector_destino,
            defaults={"estado": PreparacionPedidoSector.Estado.PENDIENTE},
        )
        # Barra del pedido mixto: con producto de barra en preparación.
        detalle_barra = DetallePedido.objects.create(
            pedido=pedido,
            producto=self.producto,
            cantidad=1,
        )
        PreparacionPedidoSector.objects.update_or_create(
            pedido=pedido,
            sector=self.barra,
            defaults={"estado": PreparacionPedidoSector.Estado.EN_PREPARACION},
        )
        AvisoRetiro.objects.create(
            pedido=pedido,
            origen=AvisoRetiro.Origen.COCINA,
            destinatario=self.mozo,
            generado_por=self.usuario_barra,
            mensaje="Cocina lista",
        )
        total = "3200.00"
        importes = [{"medio": "EFECTIVO", "importe": total}]

        response = self.pagar(total=total, importes=importes)

        self.assert_cobro_rechazado(response, "en preparación")
        self.assertIn("Producto de cobro", str(response.data["detail"]))
        self.assertNotIn("Pizza", str(response.data["detail"]))

        PreparacionPedidoSector.objects.filter(
            pedido=pedido,
            sector=self.barra,
        ).update(estado=PreparacionPedidoSector.Estado.LISTO)
        response = self.pagar(total=total, importes=importes)
        self.assert_cobro_rechazado(response, "listo, sin retiro habilitado")

        AvisoRetiro.objects.create(
            pedido=pedido,
            origen=AvisoRetiro.Origen.BARRA,
            destinatario=self.mozo,
            mensaje="Barra lista",
        )
        response = self.pagar(total=total, importes=importes)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(detalle_barra.pk)

    def test_retiro_de_cocina_no_habilita_producto_de_barra_pendiente(self):
        PreparacionPedidoSector.objects.filter(pedido=self.pedido).update(
            estado=PreparacionPedidoSector.Estado.PENDIENTE,
        )
        AvisoRetiro.objects.filter(pedido=self.pedido).delete()
        AvisoRetiro.objects.create(
            pedido=self.pedido,
            origen=AvisoRetiro.Origen.COCINA,
            destinatario=self.mozo,
            generado_por=self.usuario_barra,
            mensaje="Cocina lista",
        )

        self.assert_cobro_rechazado(self.pagar(), "pendiente de preparación")

    def test_cocina_con_retiro_cancelada_totalmente_no_bloquea(self):
        pizza = self.crear_producto_cocina()
        pedido, detalle = self.crear_pedido_adicional(pizza)
        preparar_pedido_para_cierre(
            pedido,
            estado=PreparacionPedidoSector.Estado.PENDIENTE,
            habilitar_retiro=False,
        )
        SolicitudCancelacionDetalle.objects.create(
            detalle=detalle,
            solicitante=self.mozo,
            resuelto_por=self.usuario_barra,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="x",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
        )

        response = self.pagar()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
    def test_aviso_de_barra_no_habilita_producto_de_cocina(self):
        pizza = self.crear_producto_cocina()
        pedido, _ = self.crear_pedido_adicional(pizza)
        preparar_pedido_para_cierre(pedido)
        AvisoRetiro.objects.filter(
            pedido=pedido,
            origen=AvisoRetiro.Origen.COCINA,
        ).delete()

        response = self.pagar(
            total="2000.00",
            importes=[{"medio": "EFECTIVO", "importe": "2000.00"}],
        )

        self.assert_cobro_rechazado(response, "sin retiro habilitado")

    def test_varios_pedidos_todos_deben_estar_listos_y_habilitados(self):
        segundo, _ = self.crear_pedido_adicional()
        tercero, _ = self.crear_pedido_adicional()
        preparar_pedido_para_cierre(segundo)
        preparar_pedido_para_cierre(
            tercero,
            estado=PreparacionPedidoSector.Estado.EN_PREPARACION,
            habilitar_retiro=False,
        )
        total = "3600.00"
        importes = [{"medio": "EFECTIVO", "importe": total}]

        response = self.pagar(total=total, importes=importes)

        self.assert_cobro_rechazado(response, f"Pedido {tercero.pk}")
        self.assertNotIn(f"Pedido {segundo.pk}:", str(response.data["detail"]))

        preparar_pedido_para_cierre(tercero)
        response = self.pagar(total=total, importes=importes)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.CERRADA)

    def test_producto_totalmente_cancelado_no_bloquea_el_cierre(self):
        pedido_pendiente, detalle = self.crear_pedido_adicional()
        preparar_pedido_para_cierre(
            pedido_pendiente,
            estado=PreparacionPedidoSector.Estado.PENDIENTE,
            habilitar_retiro=False,
        )
        SolicitudCancelacionDetalle.objects.create(
            detalle=detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Cancelado antes de preparar",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
            resuelto_por=self.usuario_barra,
            fecha_resolucion=timezone.now(),
        )

        response = self.pagar()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_cancelacion_parcial_aceptada_no_oculta_unidades_vigentes_pendientes(self):
        pedido_pendiente, detalle = self.crear_pedido_adicional(cantidad=2)
        preparar_pedido_para_cierre(
            pedido_pendiente,
            estado=PreparacionPedidoSector.Estado.PENDIENTE,
            habilitar_retiro=False,
        )
        SolicitudCancelacionDetalle.objects.create(
            detalle=detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Una unidad menos",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
            resuelto_por=self.usuario_barra,
            fecha_resolucion=timezone.now(),
        )

        response = self.pagar(
            total="2400.00",
            importes=[{"medio": "EFECTIVO", "importe": "2400.00"}],
        )

        self.assert_cobro_rechazado(response, "1 x Producto de cobro")

    def test_cancelacion_pendiente_sigue_bloqueando_aunque_todo_este_listo(self):
        SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Pendiente de resolver",
        )

        response = self.pagar()

        self.assert_cobro_rechazado(response, "solicitudes de cancelación pendientes")

    def test_cuenta_sin_pedidos_cierra_con_total_cero(self):
        self.pedido.detalles.all().delete()
        self.pedido.delete()

        response = self.pagar(total="0.00", importes=[])

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.CERRADA)

    def test_rechazo_por_pendientes_permite_cobrar_luego_con_nueva_clave(self):
        PreparacionPedidoSector.objects.filter(pedido=self.pedido).update(
            estado=PreparacionPedidoSector.Estado.EN_PREPARACION,
        )
        self.assert_cobro_rechazado(self.pagar())

        PreparacionPedidoSector.objects.filter(pedido=self.pedido).update(
            estado=PreparacionPedidoSector.Estado.LISTO,
        )
        response = self.pagar()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(CobroCuenta.objects.count(), 1)

    def test_cobro_usa_cantidad_vigente_y_conserva_cancelaciones(self):
        self.detalle.cantidad = 2
        self.detalle.save()
        solicitud = SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Unidad cancelada",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
            resuelto_por=self.usuario_barra,
            fecha_resolucion=timezone.now(),
        )

        response = self.pagar(total="1200.00")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.cuenta.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertEqual(self.cuenta.pedidos.get().detalles.get().cantidad, 2)
        self.assertEqual(solicitud.estado, SolicitudCancelacionDetalle.Estado.ACEPTADA)
        self.assertEqual(
            CobroCuenta.objects.get(cuenta=self.cuenta).total_cobrado,
            Decimal("1200.00"),
        )

    def test_importes_invalidos_insuficientes_y_excesivos_no_cierran(self):
        casos = [
            [{"medio": "EFECTIVO", "importe": "-1.00"}],
            [{"medio": "EFECTIVO", "importe": "0.00"}],
            [{"medio": "EFECTIVO", "importe": "1199.99"}],
            [{"medio": "EFECTIVO", "importe": "1200.01"}],
        ]
        for importes in casos:
            with self.subTest(importes=importes):
                response = self.pagar(importes=importes)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(CobroCuenta.objects.count(), 0)
                self.cuenta.refresh_from_db()
                self.assertEqual(self.cuenta.estado, Cuenta.Estado.ABIERTA)

    def test_importe_enviado_no_reemplaza_total_calculado_por_servidor(self):
        response = self.pagar(
            total="999.00",
            importes=[{"medio": "EFECTIVO", "importe": "999.00"}],
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(CobroCuenta.objects.count(), 0)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.ABIERTA)

    def test_total_cero_cierra_sin_registrar_pagos(self):
        solicitud = SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Se canceló toda la unidad",
            estado=SolicitudCancelacionDetalle.Estado.ACEPTADA,
            resuelto_por=self.usuario_barra,
            fecha_resolucion=timezone.now(),
        )
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.ABIERTA)

        response = self.pagar(total="0.00", importes=[])

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["total_cobrado"], "0.00")
        self.assertEqual(response.data["importes"], [])
        self.cuenta.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.CERRADA)
        self.assertEqual(solicitud.estado, SolicitudCancelacionDetalle.Estado.ACEPTADA)
        self.assertEqual(self.cuenta.pedidos.count(), 1)

    def test_cancelacion_pendiente_impide_cerrar(self):
        SolicitudCancelacionDetalle.objects.create(
            detalle=self.detalle,
            solicitante=self.mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="A confirmar",
        )

        response = self.pagar()

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(CobroCuenta.objects.filter(cuenta=self.cuenta).exists())
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.ABIERTA)

    def test_solo_responsable_puede_cobrar_y_cuenta_historica_no_se_asigna(self):
        for usuario in [self.otro_mozo, self.usuario_barra]:
            self.client.force_authenticate(user=usuario)
            response = self.client.post(
                self.url,
                {
                    "clave_idempotencia": uuid4(),
                    "total_esperado": "1200.00",
                    "importes": [
                        {"medio": "EFECTIVO", "importe": "1200.00"},
                    ],
                },
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.cuenta.mozo_responsable = None
        self.cuenta.save(update_fields=["mozo_responsable"])
        self.client.force_authenticate(user=self.mozo)
        response = self.client.post(
            self.url,
            {
                "clave_idempotencia": uuid4(),
                "total_esperado": "1200.00",
                "importes": [{"medio": "EFECTIVO", "importe": "1200.00"}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("histórica", str(response.data))
        self.assertFalse(CobroCuenta.objects.exists())

    def test_reintento_idempotente_devuelve_cobro_y_datos_distintos_conflictuan(self):
        clave = uuid4()
        importes = [
            {"medio": "EFECTIVO", "importe": "600.00"},
            {"medio": "TARJETA", "importe": "600.00"},
        ]
        primera = self.pagar(importes=importes, clave=clave)
        repetida = self.pagar(importes=importes, clave=clave)
        distinta = self.pagar(
            importes=[
                {"medio": "TRANSFERENCIA", "importe": "1200.00"},
            ],
            clave=clave,
        )

        self.assertEqual(primera.status_code, status.HTTP_201_CREATED)
        self.assertEqual(repetida.status_code, status.HTTP_200_OK)
        self.assertEqual(repetida.data["id"], primera.data["id"])
        self.assertEqual(distinta.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(CobroCuenta.objects.count(), 1)
        self.assertEqual(ImportePagoCuenta.objects.count(), 2)

    def test_error_al_preparar_respuesta_no_confirma_cobro_ni_cierre(self):
        with patch(
            "pedidos.views.CobroCuentaSerializer.data",
            new_callable=PropertyMock,
            side_effect=RuntimeError("Error simulado al serializar el cobro."),
        ):
            with self.assertRaises(RuntimeError):
                self.pagar()

        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.estado, Cuenta.Estado.ABIERTA)
        self.assertFalse(CobroCuenta.objects.filter(cuenta=self.cuenta).exists())
        self.assertFalse(ImportePagoCuenta.objects.exists())

    def test_cuenta_cerrada_rechaza_pedido_y_cancelacion_y_mesa_admite_nueva_cuenta(self):
        original_order_id = self.pedido.pk
        closed_response = self.pagar()
        self.assertEqual(closed_response.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.mozo)
        old_account_order = self.client.post(
            reverse("pedido-create"),
            {
                "mesa": self.mesa.pk,
                "cuenta": self.cuenta.pk,
                "detalles": [{"producto": self.producto.pk, "cantidad": 1}],
            },
            format="json",
        )
        old_account_cancellation = self.client.post(
            reverse(
                "detalle-solicitar-cancelacion",
                args=[self.cuenta.pk, self.detalle.pk],
            ),
            {
                "clave_idempotencia": uuid4(),
                "cantidad": 1,
                "motivo": "Cuenta cerrada",
            },
            format="json",
        )
        self.assertEqual(old_account_order.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(old_account_cancellation.status_code, status.HTTP_404_NOT_FOUND)

        new_order_response = self.client.post(
            reverse("pedido-mesa-create"),
            {
                "mesa": self.mesa.pk,
                "detalles": [{"producto": self.producto.pk, "cantidad": 2}],
            },
            format="json",
        )
        self.assertEqual(new_order_response.status_code, status.HTTP_201_CREATED)
        new_account = Cuenta.objects.get(estado=Cuenta.Estado.ABIERTA, mesa=self.mesa)
        self.assertNotEqual(new_account.pk, self.cuenta.pk)
        self.assertEqual(new_account.mozo_responsable, self.mozo)
        self.assertEqual(new_account.pedidos.count(), 1)
        self.assertEqual(self.cuenta.pedidos.count(), 1)
        self.assertEqual(self.cuenta.pedidos.get().pk, original_order_id)
        self.assertEqual(CobroCuenta.objects.get(cuenta=self.cuenta).total_cobrado, Decimal("1200.00"))


class CobroCuentaConcurrenteTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_cobro_concurrente_con_carga_no_agrega_pedido_a_cuenta_cerrada(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        mozo = User.objects.create_user(
            username="cobro_concurrente",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=salon,
        )
        abrir_turno_de_prueba(barra)
        mesa = Mesa.objects.create(numero=131)
        cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=mozo)
        categoria = Categoria.objects.create(nombre="Cobro concurrente")
        producto = Producto.objects.create(
            nombre="Producto concurrente",
            precio=Decimal("100.00"),
            categoria=categoria,
            sector_destino=barra,
        )
        pedido = Pedido.objects.create(mesa=mesa, cuenta=cuenta, mozo=mozo)
        DetallePedido.objects.create(pedido=pedido, producto=producto, cantidad=1)
        preparar_pedido_para_cierre(pedido)
        barrier = Barrier(2)
        results = {}
        errors = []

        def post(name, url, payload):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=mozo.pk))
                barrier.wait(timeout=5)
                results[name] = client.post(url, payload, format="json")
            except Exception as error:
                errors.append(error)
            finally:
                close_old_connections()

        payment_thread = Thread(
            target=post,
            args=(
                "payment",
                reverse("cuenta-cobrar", args=[cuenta.pk]),
                {
                    "clave_idempotencia": uuid4(),
                    "total_esperado": "100.00",
                    "importes": [{"medio": "EFECTIVO", "importe": "100.00"}],
                },
            ),
        )
        order_thread = Thread(
            target=post,
            args=(
                "order",
                reverse("pedido-mesa-create"),
                {
                    "mesa": mesa.pk,
                    "detalles": [{"producto": producto.pk, "cantidad": 1}],
                },
            ),
        )
        payment_thread.start()
        order_thread.start()
        payment_thread.join(timeout=10)
        order_thread.join(timeout=10)

        self.assertFalse(payment_thread.is_alive())
        self.assertFalse(order_thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results["order"].status_code, status.HTTP_201_CREATED)
        cuenta.refresh_from_db()
        if results["payment"].status_code == status.HTTP_201_CREATED:
            self.assertEqual(cuenta.estado, Cuenta.Estado.CERRADA)
            self.assertEqual(cuenta.pedidos.count(), 1)
            self.assertEqual(
                Cuenta.objects.filter(mesa=mesa, estado=Cuenta.Estado.ABIERTA).count(),
                1,
            )
        else:
            self.assertEqual(results["payment"].status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(cuenta.estado, Cuenta.Estado.ABIERTA)
            self.assertEqual(cuenta.pedidos.count(), 2)

    @skipUnlessDBFeature("has_select_for_update")
    def test_doble_envio_concurrente_devuelve_un_unico_cobro(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        mozo = User.objects.create_user(
            username="cobro_duplicado_concurrente",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=salon,
        )
        abrir_turno_de_prueba(barra)
        mesa = Mesa.objects.create(numero=132)
        cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=mozo)
        categoria = Categoria.objects.create(nombre="Cobro duplicado")
        producto = Producto.objects.create(
            nombre="Producto duplicado",
            precio=Decimal("100.00"),
            categoria=categoria,
            sector_destino=barra,
        )
        pedido = Pedido.objects.create(mesa=mesa, cuenta=cuenta, mozo=mozo)
        DetallePedido.objects.create(pedido=pedido, producto=producto, cantidad=1)
        preparar_pedido_para_cierre(pedido)
        barrier = Barrier(2)
        results = []
        errors = []
        key = uuid4()

        def post_cobro():
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=mozo.pk))
                barrier.wait(timeout=5)
                results.append(
                    client.post(
                        reverse("cuenta-cobrar", args=[cuenta.pk]),
                        {
                            "clave_idempotencia": key,
                            "total_esperado": "100.00",
                            "importes": [
                                {"medio": "EFECTIVO", "importe": "100.00"},
                            ],
                        },
                        format="json",
                    ),
                )
            except Exception as error:
                errors.append(error)
            finally:
                close_old_connections()

        threads = [Thread(target=post_cobro) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(sorted(result.status_code for result in results), [200, 201])
        self.assertEqual(CobroCuenta.objects.filter(cuenta=cuenta).count(), 1)
        self.assertEqual(ImportePagoCuenta.objects.filter(cobro__cuenta=cuenta).count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_cobro_espera_al_cierre_concurrente_del_turno_y_es_rechazado(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        mozo = User.objects.create_user(
            username="cobro_vs_cierre",
            password=uuid4().hex,
            rol=User.Rol.MOZO,
            sector=salon,
        )
        turno = abrir_turno_de_prueba(barra)
        mesa = Mesa.objects.create(numero=134)
        cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=mozo)
        categoria = Categoria.objects.create(nombre="Cobro vs cierre")
        producto = Producto.objects.create(
            nombre="Producto vs cierre",
            precio=Decimal("100.00"),
            categoria=categoria,
            sector_destino=barra,
        )
        pedido = Pedido.objects.create(mesa=mesa, cuenta=cuenta, mozo=mozo)
        DetallePedido.objects.create(pedido=pedido, producto=producto, cantidad=1)
        preparar_pedido_para_cierre(pedido)
        lock_taken = Event()
        results = {}
        errors = []

        def closer():
            close_old_connections()
            try:
                with transaction.atomic():
                    Turno.objects.select_for_update().get(pk=turno.pk)
                    lock_taken.set()
                    time.sleep(1.5)
                    Turno.objects.filter(pk=turno.pk).update(
                        estado=Turno.Estado.CERRADO,
                        fecha_cierre=timezone.now() + timedelta(seconds=1),
                        cerrado_por=turno.abierto_por,
                    )
            except Exception as error:
                errors.append(error)
            finally:
                close_old_connections()

        def payer():
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=mozo.pk))
                lock_taken.wait(timeout=5)
                results["payment"] = client.post(
                    reverse("cuenta-cobrar", args=[cuenta.pk]),
                    {
                        "clave_idempotencia": uuid4(),
                        "total_esperado": "100.00",
                        "importes": [{"medio": "EFECTIVO", "importe": "100.00"}],
                    },
                    format="json",
                )
            except Exception as error:
                errors.append(error)
            finally:
                close_old_connections()

        threads = [Thread(target=closer), Thread(target=payer)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(results["payment"].status_code, status.HTTP_409_CONFLICT)
        self.assertIn("No hay un turno abierto", str(results["payment"].data["detail"]))
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.estado, Cuenta.Estado.ABIERTA)
        self.assertFalse(CobroCuenta.objects.exists())
        self.assertFalse(ImportePagoCuenta.objects.exists())

    @skipUnlessDBFeature("has_select_for_update")
    def test_cobros_concurrentes_de_cuentas_distintas_usan_el_mismo_turno(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        turno = abrir_turno_de_prueba(barra)
        categoria = Categoria.objects.create(nombre="Cobros paralelos")
        producto = Producto.objects.create(
            nombre="Producto paralelo",
            precio=Decimal("100.00"),
            categoria=categoria,
            sector_destino=barra,
        )
        cuentas = []
        for indice in range(2):
            mozo = User.objects.create_user(
                username=f"cobro_paralelo_{indice}",
                password=uuid4().hex,
                rol=User.Rol.MOZO,
                sector=salon,
            )
            mesa = Mesa.objects.create(numero=135 + indice)
            cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=mozo)
            pedido = Pedido.objects.create(mesa=mesa, cuenta=cuenta, mozo=mozo)
            DetallePedido.objects.create(
                pedido=pedido,
                producto=producto,
                cantidad=1,
            )
            preparar_pedido_para_cierre(pedido)
            cuentas.append((cuenta, mozo))
        barrier = Barrier(2)
        results = []
        errors = []

        def pagar(cuenta, mozo):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=mozo.pk))
                barrier.wait(timeout=5)
                results.append(
                    client.post(
                        reverse("cuenta-cobrar", args=[cuenta.pk]),
                        {
                            "clave_idempotencia": uuid4(),
                            "total_esperado": "100.00",
                            "importes": [{"medio": "TARJETA", "importe": "100.00"}],
                        },
                        format="json",
                    ),
                )
            except Exception as error:
                errors.append(error)
            finally:
                close_old_connections()

        threads = [Thread(target=pagar, args=pair) for pair in cuentas]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual([r.status_code for r in results], [201, 201])
        self.assertEqual(turno.cobros.count(), 2)
        self.assertEqual(CobroCuenta.objects.filter(turno__isnull=True).count(), 0)

    @skipUnlessDBFeature("has_select_for_update")
    def test_cobro_concurrente_con_resolucion_no_cierra_con_total_desactualizado(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        mozo = User.objects.create_user(
            username="cobro_cancelacion_concurrente",
            password="test-password",
            rol=User.Rol.MOZO,
            sector=salon,
        )
        usuario_barra = User.objects.create_user(
            username="barra_cobro_concurrente",
            password="test-password",
            rol=User.Rol.BARRA,
            sector=barra,
        )
        mesa = Mesa.objects.create(numero=133)
        cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=mozo)
        categoria = Categoria.objects.create(nombre="Resolución concurrente")
        producto = Producto.objects.create(
            nombre="Producto resolución",
            precio=Decimal("100.00"),
            categoria=categoria,
            sector_destino=barra,
        )
        pedido = Pedido.objects.create(mesa=mesa, cuenta=cuenta, mozo=mozo)
        detalle = DetallePedido.objects.create(
            pedido=pedido,
            producto=producto,
            cantidad=1,
        )
        preparar_pedido_para_cierre(pedido)
        solicitud = SolicitudCancelacionDetalle.objects.create(
            detalle=detalle,
            solicitante=mozo,
            clave_idempotencia=uuid4(),
            cantidad=1,
            motivo="Resolución concurrente",
        )
        barrier = Barrier(2)
        results = {}
        errors = []

        def post(name, user, url, payload):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=user.pk))
                barrier.wait(timeout=5)
                results[name] = client.post(url, payload, format="json")
            except Exception as error:
                errors.append(error)
            finally:
                close_old_connections()

        payment_thread = Thread(
            target=post,
            args=(
                "payment",
                mozo,
                reverse("cuenta-cobrar", args=[cuenta.pk]),
                {
                    "clave_idempotencia": uuid4(),
                    "total_esperado": "100.00",
                    "importes": [{"medio": "EFECTIVO", "importe": "100.00"}],
                },
            ),
        )
        resolution_thread = Thread(
            target=post,
            args=(
                "resolution",
                usuario_barra,
                reverse("cancelacion-resolver", args=[solicitud.pk]),
                {"estado": SolicitudCancelacionDetalle.Estado.ACEPTADA},
            ),
        )
        payment_thread.start()
        resolution_thread.start()
        payment_thread.join(timeout=10)
        resolution_thread.join(timeout=10)

        self.assertFalse(payment_thread.is_alive())
        self.assertFalse(resolution_thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results["payment"].status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(results["resolution"].status_code, status.HTTP_200_OK)
        cuenta.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertEqual(cuenta.estado, Cuenta.Estado.ABIERTA)
        self.assertEqual(solicitud.estado, SolicitudCancelacionDetalle.Estado.ACEPTADA)
        self.assertFalse(CobroCuenta.objects.filter(cuenta=cuenta).exists())


class TurnoModelTests(TestCase):
    def setUp(self):
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.barra_user = User.objects.create_user(
            username="turno_barra",
            password="x",
            rol=User.Rol.BARRA,
            sector=barra,
        )

    def crear_turno(self, tipo=Turno.Tipo.TURNO_1, importe="0.00", **extra):
        extra.setdefault("clave_idempotencia", uuid4())
        return Turno.objects.create(
            tipo_turno=tipo,
            abierto_por=self.barra_user,
            importe_inicial_caja=Decimal(importe),
            **extra,
        )

    def cerrar(self, turno):
        turno.estado = Turno.Estado.CERRADO
        turno.fecha_cierre = timezone.now()
        turno.cerrado_por = self.barra_user
        turno.save()

    def test_turno_1_con_caja_inicial_cero(self):
        turno = self.crear_turno(Turno.Tipo.TURNO_1, "0.00")

        turno.full_clean()
        self.assertEqual(turno.estado, Turno.Estado.ABIERTO)
        self.assertEqual(turno.importe_inicial_caja, Decimal("0.00"))
        self.assertIsNone(turno.fecha_cierre)
        self.assertIsNone(turno.cerrado_por)

    def test_turno_2_con_caja_inicial_valida(self):
        turno = self.crear_turno(Turno.Tipo.TURNO_2, "15000.50")

        turno.full_clean()
        turno.refresh_from_db()
        self.assertEqual(turno.tipo_turno, Turno.Tipo.TURNO_2)
        self.assertEqual(turno.importe_inicial_caja, Decimal("15000.50"))

    def test_rechaza_caja_inicial_negativa_en_validacion(self):
        turno = Turno(
            tipo_turno=Turno.Tipo.TURNO_1,
            abierto_por=self.barra_user,
            importe_inicial_caja=Decimal("-1.00"),
            clave_idempotencia=uuid4(),
        )

        with self.assertRaises(ValidationError) as contexto:
            turno.full_clean()
        self.assertIn("importe_inicial_caja", contexto.exception.message_dict)

    def test_rechaza_tipo_invalido_en_validacion(self):
        turno = Turno(
            tipo_turno="TURNO_3",
            abierto_por=self.barra_user,
            importe_inicial_caja=Decimal("0.00"),
            clave_idempotencia=uuid4(),
        )

        with self.assertRaises(ValidationError) as contexto:
            turno.full_clean()
        self.assertIn("tipo_turno", contexto.exception.message_dict)

    def test_base_rechaza_caja_inicial_negativa(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(importe="-0.01")
        self.assertFalse(Turno.objects.exists())

    def test_base_rechaza_tipo_invalido(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(tipo="TURNO_3")
        self.assertFalse(Turno.objects.exists())

    def test_base_rechaza_estado_invalido(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(estado="PAUSADO")
        self.assertFalse(Turno.objects.exists())

    def test_base_rechaza_dos_turnos_abiertos_del_mismo_tipo(self):
        self.crear_turno(Turno.Tipo.TURNO_1)

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(Turno.Tipo.TURNO_1)
        self.assertEqual(Turno.objects.count(), 1)

    def test_base_rechaza_turno_1_y_turno_2_abiertos_a_la_vez(self):
        self.crear_turno(Turno.Tipo.TURNO_1)

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(Turno.Tipo.TURNO_2)
        self.assertEqual(Turno.objects.count(), 1)

    def test_permite_abrir_nuevo_turno_tras_cerrar_el_anterior(self):
        primero = self.crear_turno(Turno.Tipo.TURNO_1)
        self.cerrar(primero)

        segundo = self.crear_turno(Turno.Tipo.TURNO_2, "500.00")

        self.assertEqual(Turno.objects.count(), 2)
        self.assertEqual(
            list(Turno.objects.filter(estado=Turno.Estado.ABIERTO)),
            [segundo],
        )

    def test_permite_varios_turnos_cerrados_del_mismo_tipo(self):
        for _ in range(3):
            self.cerrar(self.crear_turno(Turno.Tipo.TURNO_2))

        self.assertEqual(
            Turno.objects.filter(estado=Turno.Estado.CERRADO).count(),
            3,
        )

    def test_cada_apertura_es_una_instancia_historica_distinta(self):
        primero = self.crear_turno(Turno.Tipo.TURNO_1)
        self.cerrar(primero)
        segundo = self.crear_turno(Turno.Tipo.TURNO_1)

        self.assertNotEqual(primero.pk, segundo.pk)
        self.assertNotEqual(primero.clave_idempotencia, segundo.clave_idempotencia)

    def test_base_rechaza_clave_idempotencia_repetida(self):
        clave = uuid4()
        turno = self.crear_turno()
        self.cerrar(turno)
        Turno.objects.filter(pk=turno.pk).update(clave_idempotencia=clave)

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(clave_idempotencia=clave)

    def test_base_rechaza_turno_abierto_con_datos_de_cierre(self):
        cierre = timezone.now() + timedelta(hours=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(
                fecha_cierre=cierre,
                cerrado_por=self.barra_user,
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(fecha_cierre=cierre)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(cerrado_por=self.barra_user)

    def test_base_rechaza_turno_cerrado_sin_datos_completos_de_cierre(self):
        for extra in [
            {},
            {"fecha_cierre": timezone.now() + timedelta(hours=1)},
            {"cerrado_por": self.barra_user},
        ]:
            with self.subTest(extra=extra):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self.crear_turno(estado=Turno.Estado.CERRADO, **extra)

    def test_turno_abierto_con_fecha_cierre_nula_es_valido(self):
        turno = self.crear_turno()

        turno.full_clean()
        turno.refresh_from_db()
        self.assertIsNone(turno.fecha_cierre)

    def test_base_rechaza_cierre_anterior_a_la_apertura(self):
        apertura = timezone.now()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_turno(
                estado=Turno.Estado.CERRADO,
                fecha_apertura=apertura,
                fecha_cierre=apertura - timedelta(seconds=1),
                cerrado_por=self.barra_user,
            )
        self.assertFalse(Turno.objects.exists())

    def test_turno_cerrado_con_cierre_posterior_a_la_apertura_es_valido(self):
        apertura = timezone.now()
        turno = self.crear_turno(
            estado=Turno.Estado.CERRADO,
            fecha_apertura=apertura,
            fecha_cierre=apertura + timedelta(hours=8),
            cerrado_por=self.barra_user,
        )

        turno.full_clean()
        self.assertEqual(Turno.objects.count(), 1)

    def test_turno_cerrado_con_cierre_igual_a_la_apertura_es_valido(self):
        apertura = timezone.now()
        self.crear_turno(
            estado=Turno.Estado.CERRADO,
            fecha_apertura=apertura,
            fecha_cierre=apertura,
            cerrado_por=self.barra_user,
        )

        self.assertEqual(Turno.objects.count(), 1)

    def test_turno_cerrado_con_datos_de_cierre_es_valido(self):
        turno = self.crear_turno(
            estado=Turno.Estado.CERRADO,
            fecha_cierre=timezone.now() + timedelta(hours=1),
            cerrado_por=self.barra_user,
        )

        turno.full_clean()

    def test_base_rechaza_reabrir_turno_si_ya_hay_otro_abierto(self):
        cerrado = self.crear_turno(Turno.Tipo.TURNO_1)
        self.cerrar(cerrado)
        self.crear_turno(Turno.Tipo.TURNO_2)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Turno.objects.filter(pk=cerrado.pk).update(
                estado=Turno.Estado.ABIERTO,
                fecha_cierre=None,
                cerrado_por=None,
            )

    def test_turno_puede_cruzar_medianoche_sin_dividirse(self):
        inicio = timezone.now().replace(hour=20, minute=0, second=0, microsecond=0)
        turno = self.crear_turno(Turno.Tipo.TURNO_2, fecha_apertura=inicio)
        turno.estado = Turno.Estado.CERRADO
        turno.fecha_cierre = inicio + timedelta(hours=8)
        turno.cerrado_por = self.barra_user
        turno.save()

        turno.refresh_from_db()
        self.assertEqual(Turno.objects.count(), 1)
        self.assertEqual(
            turno.fecha_cierre - turno.fecha_apertura,
            timedelta(hours=8),
        )


class CobroCuentaTurnoTests(TestCase):
    def setUp(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.mozo = User.objects.create_user(
            username="cobro_turno_mozo",
            password="x",
            rol=User.Rol.MOZO,
            sector=salon,
        )
        self.barra_user = User.objects.create_user(
            username="cobro_turno_barra",
            password="x",
            rol=User.Rol.BARRA,
            sector=barra,
        )
        self.mesa = Mesa.objects.create(numero=140)

    def crear_cobro(self, turno=None, numero=0):
        mesa = Mesa.objects.create(numero=150 + numero)
        cuenta = Cuenta.objects.create(
            mesa=mesa,
            mozo_responsable=self.mozo,
            estado=Cuenta.Estado.CERRADA,
        )
        return CobroCuenta.objects.create(
            cuenta=cuenta,
            mozo=self.mozo,
            turno=turno,
            total_cobrado=Decimal("0.00"),
            total_esperado=Decimal("0.00"),
            clave_idempotencia=uuid4(),
        )

    def test_cobro_historico_se_conserva_con_turno_nulo(self):
        cobro = self.crear_cobro()

        cobro.refresh_from_db()
        self.assertIsNone(cobro.turno)
        cobro.full_clean(exclude=["cuenta"])

    def test_cobro_puede_asociarse_a_un_turno(self):
        turno = Turno.objects.create(
            tipo_turno=Turno.Tipo.TURNO_2,
            abierto_por=self.barra_user,
            importe_inicial_caja=Decimal("0.00"),
            clave_idempotencia=uuid4(),
        )
        cobro = self.crear_cobro(turno)

        self.assertEqual(list(turno.cobros.all()), [cobro])

    def test_no_se_puede_eliminar_un_turno_con_cobros(self):
        turno = Turno.objects.create(
            tipo_turno=Turno.Tipo.TURNO_1,
            abierto_por=self.barra_user,
            importe_inicial_caja=Decimal("0.00"),
            clave_idempotencia=uuid4(),
        )
        self.crear_cobro(turno)

        with self.assertRaises(ProtectedError):
            turno.delete()


class TurnoEndpointsMixin:
    def crear_usuarios(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.barra = User.objects.create_user(
            username="t_barra", password="x",
            rol=User.Rol.BARRA, sector=barra,
        )
        self.otra_barra = User.objects.create_user(
            username="t_otra_barra", password="x",
            rol=User.Rol.BARRA, sector=barra,
        )
        self.barra_sector_incorrecto = User.objects.create_user(
            username="t_barra_mal", password="x",
            rol=User.Rol.BARRA, sector=salon,
        )
        self.mozo = User.objects.create_user(
            username="t_mozo", password="x",
            rol=User.Rol.MOZO, sector=salon,
        )
        self.cocina = User.objects.create_user(
            username="t_cocina", password="x",
            rol=User.Rol.COCINA, sector=pizza,
        )
        self.admin = User.objects.create_user(
            username="t_admin", password="x", rol=User.Rol.ADMINISTRADOR,
        )

    def payload(self, **cambios):
        datos = {
            "tipo_turno": "TURNO_1",
            "importe_inicial_caja": "1500.00",
            "clave_idempotencia": str(uuid4()),
        }
        datos.update(cambios)
        return datos


class AbrirTurnoAPITests(TurnoEndpointsMixin, APITestCase):
    def setUp(self):
        self.crear_usuarios()
        self.url = reverse("turno-abrir")

    def abrir(self, usuario=None, **cambios):
        if usuario is not False:
            self.client.force_authenticate(user=usuario or self.barra)
        return self.client.post(self.url, self.payload(**cambios), format="json")

    def test_barra_abre_turno_1(self):
        response = self.abrir(tipo_turno="TURNO_1")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["tipo_turno"], "TURNO_1")
        self.assertEqual(response.data["estado"], "ABIERTO")
        self.assertEqual(response.data["importe_inicial_caja"], "1500.00")
        self.assertEqual(response.data["abierto_por_id"], self.barra.pk)
        self.assertIsNone(response.data["fecha_cierre"])
        turno = Turno.objects.get()
        self.assertEqual(turno.abierto_por, self.barra)
        self.assertEqual(turno.estado, Turno.Estado.ABIERTO)

    def test_barra_abre_turno_2(self):
        response = self.abrir(tipo_turno="TURNO_2")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Turno.objects.get().tipo_turno, Turno.Tipo.TURNO_2)

    def test_apertura_con_importe_cero(self):
        response = self.abrir(importe_inicial_caja="0")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            Turno.objects.get().importe_inicial_caja,
            Decimal("0.00"),
        )

    def test_importe_omitido_o_vacio_equivale_a_cero_en_reintento(self):
        self.client.force_authenticate(user=self.barra)
        datos = self.payload()
        datos.pop("importe_inicial_caja")
        respuesta = self.client.post(self.url, datos, format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(respuesta.data["importe_inicial_caja"], "0.00")
        for importe in ["", "  ", "0", "0.00"]:
            with self.subTest(importe=importe):
                repetida = self.client.post(
                    self.url, {**datos, "importe_inicial_caja": importe}, format="json",
                )
                self.assertEqual(repetida.status_code, status.HTTP_200_OK)
                self.assertEqual(repetida.data["id"], respuesta.data["id"])
        self.assertEqual(Turno.objects.get().importe_inicial_caja, Decimal("0.00"))

    def test_fecha_apertura_la_define_el_servidor(self):
        antes = timezone.now()
        self.abrir()

        self.assertGreaterEqual(Turno.objects.get().fecha_apertura, antes)

    def test_rechaza_datos_invalidos_sin_crear_turnos(self):
        casos = [
            {"importe_inicial_caja": "-0.01"},
            {"importe_inicial_caja": "abc"},
            {"importe_inicial_caja": "NaN"},
            {"importe_inicial_caja": "1.234"},
            {"importe_inicial_caja": None},
            {"tipo_turno": "TURNO_3"},
            {"tipo_turno": ""},
            {"clave_idempotencia": "no-es-uuid"},
        ]
        for cambios in casos:
            with self.subTest(cambios=cambios):
                response = self.abrir(**cambios)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        for campo in ["tipo_turno", "clave_idempotencia"]:
            with self.subTest(faltante=campo):
                datos = self.payload()
                datos.pop(campo)
                response = self.client.post(self.url, datos, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Turno.objects.exists())

    def test_rechaza_campos_controlados_por_el_servidor(self):
        for campo, valor in [
            ("estado", "CERRADO"),
            ("fecha_apertura", "2020-01-01T00:00:00Z"),
            ("fecha_cierre", "2020-01-01T00:00:00Z"),
            ("abierto_por", self.admin.pk),
            ("cerrado_por", self.admin.pk),
        ]:
            with self.subTest(campo=campo):
                response = self.abrir(**{campo: valor})
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(campo, response.data)
        self.assertFalse(Turno.objects.exists())

    def test_rechaza_usuario_no_autenticado(self):
        self.client.force_authenticate(user=None)
        response = self.abrir(usuario=False)

        self.assertIn(
            response.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )
        self.assertFalse(Turno.objects.exists())

    def test_rechaza_roles_no_autorizados(self):
        for usuario in [
            self.mozo,
            self.cocina,
            self.admin,
            self.barra_sector_incorrecto,
        ]:
            with self.subTest(usuario=usuario.username):
                response = self.abrir(usuario=usuario)
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Turno.objects.exists())

    def test_segunda_apertura_con_turno_abierto_devuelve_409(self):
        self.abrir(tipo_turno="TURNO_1")

        for tipo in ["TURNO_1", "TURNO_2"]:
            with self.subTest(tipo=tipo):
                response = self.abrir(tipo_turno=tipo)
                self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
                self.assertIn("turno abierto", str(response.data["detail"]))
        self.assertEqual(Turno.objects.count(), 1)

    def test_reintento_idempotente_devuelve_el_original(self):
        clave = str(uuid4())
        primero = self.abrir(clave_idempotencia=clave)
        segundo = self.abrir(clave_idempotencia=clave)

        self.assertEqual(primero.status_code, status.HTTP_201_CREATED)
        self.assertEqual(segundo.status_code, status.HTTP_200_OK)
        self.assertEqual(segundo.data, primero.data)
        self.assertEqual(Turno.objects.count(), 1)

    def test_clave_reutilizada_con_datos_distintos_devuelve_409(self):
        clave = str(uuid4())
        self.abrir(clave_idempotencia=clave)

        for cambios in [
            {"tipo_turno": "TURNO_2"},
            {"importe_inicial_caja": "1.00"},
        ]:
            with self.subTest(cambios=cambios):
                response = self.abrir(clave_idempotencia=clave, **cambios)
                self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Turno.objects.count(), 1)

    def test_clave_de_otro_usuario_devuelve_409(self):
        clave = str(uuid4())
        self.abrir(clave_idempotencia=clave)

        response = self.abrir(usuario=self.otra_barra, clave_idempotencia=clave)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Turno.objects.count(), 1)
        self.assertEqual(Turno.objects.get().abierto_por, self.barra)

    def test_reintento_con_turno_original_cerrado_devuelve_el_original(self):
        clave = str(uuid4())
        primero = self.abrir(clave_idempotencia=clave)
        Turno.objects.update(
            estado=Turno.Estado.CERRADO,
            fecha_cierre=timezone.now() + timedelta(hours=1),
            cerrado_por=self.barra,
        )

        segundo = self.abrir(clave_idempotencia=clave)

        self.assertEqual(segundo.status_code, status.HTTP_200_OK)
        self.assertEqual(segundo.data["id"], primero.data["id"])
        self.assertEqual(segundo.data["estado"], "CERRADO")
        self.assertEqual(Turno.objects.count(), 1)

    def test_clave_usada_no_crea_otro_turno_aunque_el_original_este_cerrado(self):
        clave = str(uuid4())
        self.abrir(clave_idempotencia=clave)
        Turno.objects.update(
            estado=Turno.Estado.CERRADO,
            fecha_cierre=timezone.now() + timedelta(hours=1),
            cerrado_por=self.barra,
        )

        response = self.abrir(clave_idempotencia=clave, tipo_turno="TURNO_2")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Turno.objects.count(), 1)

    def test_permite_abrir_nuevo_turno_con_clave_nueva_tras_cerrar(self):
        self.abrir()
        Turno.objects.update(
            estado=Turno.Estado.CERRADO,
            fecha_cierre=timezone.now() + timedelta(hours=1),
            cerrado_por=self.barra,
        )

        response = self.abrir(tipo_turno="TURNO_2")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Turno.objects.count(), 2)

    def test_conflicto_no_deja_la_conexion_en_transaccion_rota(self):
        self.abrir()
        self.abrir(tipo_turno="TURNO_2")

        response = self.client.get(reverse("turno-actual"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["abierto"])

    def test_choque_con_el_indice_unico_se_convierte_en_409(self):
        # Simula la carrera: la consulta previa no ve el turno abierto, pero
        # el índice único de PostgreSQL lo rechaza al insertar.
        self.abrir()
        with patch(
            "django.db.models.query.QuerySet.exists",
            side_effect=[False, True],
        ):
            response = self.abrir(tipo_turno="TURNO_2")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Turno.objects.count(), 1)


class TurnoActualAPITests(TurnoEndpointsMixin, APITestCase):
    def setUp(self):
        self.crear_usuarios()
        self.url = reverse("turno-actual")

    def abrir_turno(self):
        return Turno.objects.create(
            tipo_turno=Turno.Tipo.TURNO_2,
            abierto_por=self.barra,
            importe_inicial_caja=Decimal("2500.00"),
            clave_idempotencia=uuid4(),
        )

    def test_sin_turno_abierto_responde_200_estable(self):
        for usuario in [self.mozo, self.barra, self.admin]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(
                    response.data,
                    {"abierto": False, "turno": None},
                )

    def test_turno_cerrado_no_cuenta_como_abierto(self):
        turno = self.abrir_turno()
        Turno.objects.filter(pk=turno.pk).update(
            estado=Turno.Estado.CERRADO,
            fecha_cierre=timezone.now() + timedelta(hours=1),
            cerrado_por=self.barra,
        )
        self.client.force_authenticate(user=self.barra)

        response = self.client.get(self.url)

        self.assertEqual(response.data, {"abierto": False, "turno": None})

    def test_barra_y_administrador_ven_toda_la_informacion(self):
        turno = self.abrir_turno()
        for usuario in [self.barra, self.admin]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertTrue(response.data["abierto"])
                datos = response.data["turno"]
                self.assertEqual(datos["id"], turno.pk)
                self.assertEqual(datos["tipo_turno"], "TURNO_2")
                self.assertEqual(datos["estado"], "ABIERTO")
                self.assertEqual(datos["importe_inicial_caja"], "2500.00")
                self.assertEqual(datos["abierto_por_id"], self.barra.pk)
                self.assertIn("fecha_apertura", datos)

    def test_mozo_no_ve_el_importe_inicial(self):
        turno = self.abrir_turno()
        self.client.force_authenticate(user=self.mozo)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        datos = response.data["turno"]
        self.assertEqual(
            set(datos),
            {"id", "tipo_turno", "tipo_turno_display", "estado", "fecha_apertura"},
        )
        self.assertEqual(datos["id"], turno.pk)
        self.assertNotIn("2500", str(response.content))

    def test_rechaza_cocina_barra_de_otro_sector_y_anonimo(self):
        self.abrir_turno()
        for usuario in [self.cocina, self.barra_sector_incorrecto]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(user=None)
        response = self.client.get(self.url)
        self.assertIn(
            response.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )

    def test_get_no_permite_escritura(self):
        self.client.force_authenticate(user=self.barra)

        response = self.client.post(self.url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class AbrirTurnoConcurrenteTests(TurnoEndpointsMixin, TransactionTestCase):
    def ejecutar_en_paralelo(self, solicitudes):
        barrier = Barrier(len(solicitudes))
        resultados = {}
        errores = []

        def enviar(nombre, usuario_id, datos):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=usuario_id))
                barrier.wait(timeout=5)
                resultados[nombre] = client.post(
                    reverse("turno-abrir"), datos, format="json",
                )
            except Exception as error:
                errores.append(error)
            finally:
                close_old_connections()

        hilos = [
            Thread(target=enviar, args=(nombre, usuario_id, datos))
            for nombre, (usuario_id, datos) in solicitudes.items()
        ]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=15)
        self.assertEqual(errores, [])
        return resultados

    @skipUnlessDBFeature("has_select_for_update")
    def test_aperturas_concurrentes_con_distinta_clave_crean_un_solo_turno(self):
        self.crear_usuarios()
        resultados = self.ejecutar_en_paralelo(
            {
                "uno": (self.barra.pk, self.payload(tipo_turno="TURNO_1")),
                "dos": (self.otra_barra.pk, self.payload(tipo_turno="TURNO_2")),
            }
        )

        codigos = sorted(r.status_code for r in resultados.values())
        self.assertEqual(codigos, [status.HTTP_201_CREATED, status.HTTP_409_CONFLICT])
        self.assertEqual(Turno.objects.count(), 1)
        self.assertEqual(
            Turno.objects.filter(estado=Turno.Estado.ABIERTO).count(),
            1,
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_aperturas_concurrentes_con_la_misma_clave_no_duplican(self):
        self.crear_usuarios()
        datos = self.payload()
        resultados = self.ejecutar_en_paralelo(
            {
                "uno": (self.barra.pk, datos),
                "dos": (self.barra.pk, dict(datos)),
            }
        )

        codigos = sorted(r.status_code for r in resultados.values())
        self.assertEqual(codigos, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        self.assertEqual(Turno.objects.count(), 1)
        ids = {r.data["id"] for r in resultados.values()}
        self.assertEqual(len(ids), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_reintento_concurrente_reconsulta_clave_si_otro_ya_abrio(self):
        from .views import AbrirTurnoView

        self.crear_usuarios()
        datos = self.payload()
        consultado = Event()
        continuar = Event()
        resultados = []
        errores = []
        original = AbrirTurnoView.respuesta_existente

        def esperar_despues_de_consulta(vista, payload):
            respuesta = original(vista, payload)
            if current_thread() is hilo and not consultado.is_set():
                consultado.set()
                if not continuar.wait(timeout=10):
                    raise TimeoutError("No se liberó el reintento.")
            return respuesta

        def reintentar():
            close_old_connections()
            try:
                cliente = APIClient()
                cliente.force_authenticate(user=User.objects.get(pk=self.barra.pk))
                resultados.append(cliente.post(reverse("turno-abrir"), datos, format="json"))
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        hilo = Thread(target=reintentar)
        with patch.object(AbrirTurnoView, "respuesta_existente", esperar_despues_de_consulta):
            hilo.start()
            try:
                self.assertTrue(consultado.wait(timeout=5))
                cliente = APIClient()
                cliente.force_authenticate(user=self.barra)
                creado = cliente.post(reverse("turno-abrir"), datos, format="json")
            finally:
                continuar.set()
                hilo.join(timeout=15)
        self.assertFalse(hilo.is_alive())
        self.assertEqual(errores, [])
        self.assertEqual(creado.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resultados[0].status_code, status.HTTP_200_OK)
        self.assertEqual(resultados[0].data["id"], creado.data["id"])
        self.assertEqual(Turno.objects.count(), 1)


class CierreRecaudacionMozoFixtures:
    def setUp(self):
        salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.mozo = User.objects.create_user(
            username="cierre_mozo",
            password="clave-de-prueba",
            rol=User.Rol.MOZO,
            sector=salon,
        )
        self.otro_mozo = User.objects.create_user(
            username="cierre_otro_mozo",
            password="clave-de-prueba",
            rol=User.Rol.MOZO,
            sector=salon,
        )
        self.barra_user = User.objects.create_user(
            username="cierre_barra",
            password="clave-de-prueba",
            rol=User.Rol.BARRA,
            sector=barra,
        )
        self.turno = self.crear_turno(Turno.Tipo.TURNO_1, cerrado=True)

    def crear_turno(self, tipo, cerrado=False):
        datos = {}
        if cerrado:
            datos = {
                "estado": Turno.Estado.CERRADO,
                "fecha_cierre": timezone.now() + timedelta(hours=1),
                "cerrado_por": self.barra_user,
            }
        return Turno.objects.create(
            tipo_turno=tipo,
            abierto_por=self.barra_user,
            importe_inicial_caja=Decimal("0.00"),
            clave_idempotencia=uuid4(),
            **datos,
        )

    def crear_cierre(self, con_importes=True, **overrides):
        """Crea la cabecera y, por defecto, tres importes coherentes.

        La base exige los tres importes al COMMIT; con_importes=False deja
        al llamador la obligación de completarlos.
        """
        datos = {
            "turno": self.turno,
            "mozo": self.mozo,
            "confirmado_por": self.barra_user,
            "clave_idempotencia": uuid4(),
            "cantidad_cobros": 2,
            "total_esperado": Decimal("1000.00"),
            "total_declarado": Decimal("1000.00"),
            "total_diferencia": Decimal("0.00"),
        }
        datos.update(overrides)
        cierre = CierreRecaudacionMozo.objects.create(**datos)
        if con_importes:
            self.completar_importes(cierre)
        return cierre

    def completar_importes(self, cierre):
        """Efectivo recibe los totales de la cabecera; los otros medios, cero."""
        for medio in CobroCuenta.Medio.values:
            efectivo = medio == CobroCuenta.Medio.EFECTIVO
            esperado = cierre.total_esperado if efectivo else Decimal("0.00")
            declarado = cierre.total_declarado if efectivo else Decimal("0.00")
            self.crear_importe(
                cierre,
                medio=medio,
                importe_esperado=esperado,
                importe_declarado=declarado,
                diferencia=declarado - esperado,
            )

    def crear_importe(self, cierre, **overrides):
        datos = {
            "cierre": cierre,
            "medio": CobroCuenta.Medio.EFECTIVO,
            "importe_esperado": Decimal("100.00"),
            "importe_declarado": Decimal("100.00"),
            "diferencia": Decimal("0.00"),
        }
        datos.update(overrides)
        return ImporteCierreRecaudacionMozo.objects.create(**datos)

    def assertRechazado(self, funcion, **kwargs):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                funcion(**kwargs)


class CierreRecaudacionMozoModelTests(CierreRecaudacionMozoFixtures, TestCase):
    # Cabecera

    def test_creacion_valida(self):
        cierre = self.crear_cierre(observaciones="Todo en orden")

        cierre.refresh_from_db()
        self.assertEqual(cierre.turno, self.turno)
        self.assertEqual(cierre.mozo, self.mozo)
        self.assertEqual(cierre.confirmado_por, self.barra_user)
        self.assertIsNotNone(cierre.fecha_confirmacion)
        self.assertEqual(cierre.observaciones, "Todo en orden")
        self.assertEqual(cierre.total_diferencia, Decimal("0.00"))

    def test_observaciones_son_opcionales(self):
        cierre = self.crear_cierre()

        self.assertEqual(cierre.observaciones, "")
        cierre.full_clean()

    def test_rechaza_dos_cierres_del_mismo_mozo_en_el_mismo_turno(self):
        self.crear_cierre()

        self.assertRechazado(self.crear_cierre)
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)

    def test_permite_cierres_del_mismo_mozo_en_turnos_distintos(self):
        otro_turno = self.crear_turno(Turno.Tipo.TURNO_2)
        self.crear_cierre()
        self.crear_cierre(turno=otro_turno)

        self.assertEqual(
            CierreRecaudacionMozo.objects.filter(mozo=self.mozo).count(),
            2,
        )

    def test_permite_cierres_de_distintos_mozos_en_el_mismo_turno(self):
        self.crear_cierre()
        self.crear_cierre(mozo=self.otro_mozo)

        self.assertEqual(self.turno.cierres_recaudacion.count(), 2)

    def test_rechaza_clave_de_idempotencia_duplicada(self):
        clave = uuid4()
        self.crear_cierre(clave_idempotencia=clave)

        self.assertRechazado(
            self.crear_cierre,
            mozo=self.otro_mozo,
            clave_idempotencia=clave,
        )

    def test_rechaza_cantidad_de_cobros_negativa(self):
        self.assertRechazado(self.crear_cierre, cantidad_cobros=-1)

    def test_rechaza_total_esperado_negativo(self):
        self.assertRechazado(
            self.crear_cierre,
            total_esperado=Decimal("-1.00"),
            total_declarado=Decimal("0.00"),
            total_diferencia=Decimal("1.00"),
        )

    def test_rechaza_total_declarado_negativo(self):
        self.assertRechazado(
            self.crear_cierre,
            total_esperado=Decimal("0.00"),
            total_declarado=Decimal("-1.00"),
            total_diferencia=Decimal("-1.00"),
        )

    def test_admite_diferencia_positiva_negativa_y_cero(self):
        faltante = self.crear_cierre(
            total_declarado=Decimal("900.00"),
            total_diferencia=Decimal("-100.00"),
        )
        sobrante = self.crear_cierre(
            mozo=self.otro_mozo,
            total_declarado=Decimal("1250.50"),
            total_diferencia=Decimal("250.50"),
        )
        exacto = self.crear_cierre(
            mozo=self.barra_user,
            total_diferencia=Decimal("0.00"),
        )

        faltante.refresh_from_db()
        sobrante.refresh_from_db()
        exacto.refresh_from_db()
        self.assertEqual(faltante.total_diferencia, Decimal("-100.00"))
        self.assertEqual(sobrante.total_diferencia, Decimal("250.50"))
        self.assertEqual(exacto.total_diferencia, Decimal("0.00"))

    def test_rechaza_total_diferencia_incoherente(self):
        self.assertRechazado(
            self.crear_cierre,
            total_declarado=Decimal("900.00"),
            total_diferencia=Decimal("0.00"),
        )
        self.assertRechazado(
            self.crear_cierre,
            total_declarado=Decimal("900.00"),
            total_diferencia=Decimal("100.00"),
        )

    # Importes por medio

    def test_importes_por_medio_con_diferencias_coherentes(self):
        cierre = self.crear_cierre(
            con_importes=False,
            total_esperado=Decimal("300.00"),
            total_declarado=Decimal("310.00"),
            total_diferencia=Decimal("10.00"),
        )
        faltante = self.crear_importe(
            cierre,
            medio=CobroCuenta.Medio.EFECTIVO,
            importe_declarado=Decimal("80.00"),
            diferencia=Decimal("-20.00"),
        )
        sobrante = self.crear_importe(
            cierre,
            medio=CobroCuenta.Medio.TRANSFERENCIA,
            importe_declarado=Decimal("130.00"),
            diferencia=Decimal("30.00"),
        )
        exacto = self.crear_importe(cierre, medio=CobroCuenta.Medio.TARJETA)

        self.assertEqual(faltante.diferencia, Decimal("-20.00"))
        self.assertEqual(sobrante.diferencia, Decimal("30.00"))
        self.assertEqual(exacto.diferencia, Decimal("0.00"))
        self.assertEqual(cierre.importes.count(), 3)

    def test_rechaza_diferencia_de_medio_incoherente(self):
        cierre = self.crear_cierre(con_importes=False)

        self.assertRechazado(
            self.crear_importe,
            cierre=cierre,
            importe_declarado=Decimal("80.00"),
            diferencia=Decimal("0.00"),
        )
        self.assertRechazado(
            self.crear_importe,
            cierre=cierre,
            importe_declarado=Decimal("80.00"),
            diferencia=Decimal("20.00"),
        )
        self.assertFalse(cierre.importes.exists())
        self.completar_importes(cierre)

    def test_rechaza_importes_esperado_y_declarado_negativos(self):
        cierre = self.crear_cierre(con_importes=False)

        self.assertRechazado(
            self.crear_importe,
            cierre=cierre,
            importe_esperado=Decimal("-10.00"),
            importe_declarado=Decimal("0.00"),
            diferencia=Decimal("10.00"),
        )
        self.assertRechazado(
            self.crear_importe,
            cierre=cierre,
            importe_esperado=Decimal("0.00"),
            importe_declarado=Decimal("-10.00"),
            diferencia=Decimal("-10.00"),
        )
        self.assertFalse(cierre.importes.exists())
        self.completar_importes(cierre)

    def test_rechaza_medio_invalido_en_postgresql(self):
        cierre = self.crear_cierre(con_importes=False)

        # create() no ejecuta full_clean(): la restricción la aplica la base.
        self.assertRechazado(
            self.crear_importe,
            cierre=cierre,
            medio="CHEQUE",
        )
        self.assertFalse(cierre.importes.exists())
        self.completar_importes(cierre)

    def test_rechaza_dos_filas_del_mismo_medio_en_un_cierre(self):
        cierre = self.crear_cierre()

        self.assertRechazado(
            self.crear_importe,
            cierre=cierre,
            medio=CobroCuenta.Medio.EFECTIVO,
        )
        self.assertEqual(cierre.importes.count(), 3)

    def test_permite_el_mismo_medio_en_cierres_distintos(self):
        self.crear_cierre()
        self.crear_cierre(mozo=self.otro_mozo)

        self.assertEqual(ImporteCierreRecaudacionMozo.objects.count(), 6)
        self.assertEqual(
            ImporteCierreRecaudacionMozo.objects.filter(
                medio=CobroCuenta.Medio.EFECTIVO,
            ).count(),
            2,
        )

    def test_registra_importes_en_cero(self):
        cierre = self.crear_cierre(
            con_importes=False,
            cantidad_cobros=0,
            total_esperado=Decimal("0.00"),
            total_declarado=Decimal("0.00"),
            total_diferencia=Decimal("0.00"),
        )
        for medio in CobroCuenta.Medio.values:
            self.crear_importe(
                cierre,
                medio=medio,
                importe_esperado=Decimal("0.00"),
                importe_declarado=Decimal("0.00"),
                diferencia=Decimal("0.00"),
            )

        self.assertEqual(cierre.importes.count(), 3)
        self.assertFalse(
            cierre.importes.exclude(importe_declarado=Decimal("0.00")).exists()
        )

    # Protección de claves foráneas

    def test_no_se_puede_eliminar_un_cierre_con_importes(self):
        cierre = self.crear_cierre()

        with self.assertRaises(ProtectedError):
            cierre.delete()

    def test_no_se_pueden_eliminar_turno_ni_usuarios_de_un_cierre(self):
        self.crear_cierre()

        for protegido in (self.turno, self.mozo, self.barra_user):
            with self.assertRaises(ProtectedError):
                protegido.delete()
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)

    # Compatibilidad con datos existentes

    def test_cierre_en_turno_con_cobros_no_modifica_los_cobros(self):
        mesa = Mesa.objects.create(numero=901)
        cuenta = Cuenta.objects.create(
            mesa=mesa,
            mozo_responsable=self.mozo,
            estado=Cuenta.Estado.CERRADA,
        )
        cobro = CobroCuenta.objects.create(
            cuenta=cuenta,
            mozo=self.mozo,
            turno=self.turno,
            total_cobrado=Decimal("1000.00"),
            total_esperado=Decimal("1000.00"),
            clave_idempotencia=uuid4(),
        )
        ImportePagoCuenta.objects.create(
            cobro=cobro,
            medio=CobroCuenta.Medio.EFECTIVO,
            importe=Decimal("1000.00"),
        )

        cierre = self.crear_cierre(cantidad_cobros=1)

        cobro.refresh_from_db()
        self.assertEqual(cobro.turno, self.turno)
        self.assertEqual(cobro.total_cobrado, Decimal("1000.00"))
        self.assertEqual(cobro.importes.count(), 1)
        self.assertEqual(list(self.turno.cobros.all()), [cobro])
        self.assertEqual(list(self.turno.cierres_recaudacion.all()), [cierre])

    def test_cobro_historico_sin_turno_no_requiere_cambios(self):
        mesa = Mesa.objects.create(numero=902)
        cuenta = Cuenta.objects.create(
            mesa=mesa,
            mozo_responsable=self.mozo,
            estado=Cuenta.Estado.CERRADA,
        )
        historico = CobroCuenta.objects.create(
            cuenta=cuenta,
            mozo=self.mozo,
            total_cobrado=Decimal("500.00"),
            total_esperado=Decimal("500.00"),
            clave_idempotencia=uuid4(),
        )

        self.crear_cierre()

        historico.refresh_from_db()
        self.assertIsNone(historico.turno)
        self.assertEqual(CobroCuenta.objects.count(), 1)

    def test_migracion_solo_crea_los_modelos_nuevos(self):
        migracion = MigrationExecutor(connection).loader.disk_migrations[
            ("pedidos", "0016_cierre_recaudacion_mozo")
        ]

        self.assertEqual(
            [type(op).__name__ for op in migracion.operations].count(
                "CreateModel"
            ),
            2,
        )
        self.assertEqual(
            {
                op.name
                for op in migracion.operations
                if type(op).__name__ == "CreateModel"
            },
            {"CierreRecaudacionMozo", "ImporteCierreRecaudacionMozo"},
        )
        self.assertEqual(
            {type(op).__name__ for op in migracion.operations},
            {"CreateModel", "AddConstraint", "RunSQL"},
        )


class CierreRecaudacionMozoInmutabilidadTests(
    CierreRecaudacionMozoFixtures,
    TestCase,
):
    def assertRechazadoPorTrigger(self, funcion):
        with self.assertRaises(IntegrityError) as contexto:
            with transaction.atomic():
                funcion()
        self.assertIn("inmutables", str(contexto.exception))

    def crear_cierre_completo(self):
        cierre = self.crear_cierre(
            con_importes=False,
            total_esperado=Decimal("300.00"),
            total_declarado=Decimal("290.00"),
            total_diferencia=Decimal("-10.00"),
        )
        for medio, declarado in zip(
            CobroCuenta.Medio.values,
            ("90.00", "100.00", "100.00"),
        ):
            self.crear_importe(
                cierre,
                medio=medio,
                importe_declarado=Decimal(declarado),
                diferencia=Decimal(declarado) - Decimal("100.00"),
            )
        return cierre

    def test_se_puede_crear_cabecera_y_tres_importes(self):
        cierre = self.crear_cierre_completo()

        self.assertEqual(cierre.importes.count(), 3)

    def test_update_de_cabecera_es_rechazado_y_no_altera_datos(self):
        cierre = self.crear_cierre_completo()

        self.assertRechazadoPorTrigger(
            lambda: CierreRecaudacionMozo.objects.filter(pk=cierre.pk).update(
                observaciones="Alterado",
            )
        )
        cierre.observaciones = "Alterado"
        self.assertRechazadoPorTrigger(cierre.save)

        cierre.refresh_from_db()
        self.assertEqual(cierre.observaciones, "")
        self.assertEqual(cierre.total_diferencia, Decimal("-10.00"))

    def test_update_de_mozo_o_turno_es_rechazado(self):
        cierre = self.crear_cierre_completo()

        self.assertRechazadoPorTrigger(
            lambda: CierreRecaudacionMozo.objects.filter(pk=cierre.pk).update(
                mozo=self.otro_mozo,
            )
        )
        cierre.refresh_from_db()
        self.assertEqual(cierre.mozo, self.mozo)

    def test_delete_de_cabecera_es_rechazado_a_nivel_sql(self):
        cierre = self.crear_cierre()

        # Un DELETE crudo evita la protección de Django (PROTECT).
        def borrar():
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM pedidos_cierrerecaudacionmozo WHERE id = %s",
                    [cierre.pk],
                )

        self.assertRechazadoPorTrigger(borrar)
        self.assertTrue(
            CierreRecaudacionMozo.objects.filter(pk=cierre.pk).exists()
        )

    def test_update_de_importe_es_rechazado_y_no_altera_datos(self):
        cierre = self.crear_cierre_completo()
        importe = cierre.importes.get(medio=CobroCuenta.Medio.EFECTIVO)

        self.assertRechazadoPorTrigger(
            lambda: ImporteCierreRecaudacionMozo.objects.filter(
                pk=importe.pk,
            ).update(
                importe_declarado=Decimal("100.00"),
                diferencia=Decimal("0.00"),
            )
        )

        importe.refresh_from_db()
        self.assertEqual(importe.importe_declarado, Decimal("90.00"))
        self.assertEqual(importe.diferencia, Decimal("-10.00"))

    def test_delete_de_importe_es_rechazado_a_nivel_sql(self):
        cierre = self.crear_cierre_completo()
        importe = cierre.importes.first()

        def borrar():
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM pedidos_importecierrerecaudacionmozo "
                    "WHERE id = %s",
                    [importe.pk],
                )

        self.assertRechazadoPorTrigger(borrar)
        self.assertEqual(cierre.importes.count(), 3)

    def test_delete_via_orm_tambien_es_rechazado(self):
        cierre = self.crear_cierre()

        # Con importes asociados, el ORM lo frena antes con ProtectedError.
        with self.assertRaises(ProtectedError):
            cierre.delete()
        # El borrado crudo del ORM evita PROTECT y llega hasta el trigger.
        self.assertRechazadoPorTrigger(
            lambda: CierreRecaudacionMozo.objects.filter(
                pk=cierre.pk,
            )._raw_delete(using="default")
        )
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)


class CierreRecaudacionMozoIntegridadCommitTests(
    CierreRecaudacionMozoFixtures,
    TransactionTestCase,
):
    """COMMIT real: la validación de los tres importes es diferida."""

    TABLA_CABECERA = "pedidos_cierrerecaudacionmozo"
    TABLA_IMPORTE = "pedidos_importecierrerecaudacionmozo"

    def crear_cierre_con_filas(self, esperado, declarado, filas):
        esperado, declarado = Decimal(esperado), Decimal(declarado)
        cierre = self.crear_cierre(
            con_importes=False,
            total_esperado=esperado,
            total_declarado=declarado,
            total_diferencia=declarado - esperado,
        )
        for medio, esp, dec in filas:
            self.crear_importe(
                cierre,
                medio=medio,
                importe_esperado=Decimal(esp),
                importe_declarado=Decimal(dec),
                diferencia=Decimal(dec) - Decimal(esp),
            )
        return cierre

    def assertCommitRechazado(self, funcion, fragmento):
        with self.assertRaises(IntegrityError) as contexto:
            with transaction.atomic():
                funcion()
        self.assertIn(fragmento, str(contexto.exception))
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 0)
        self.assertEqual(ImporteCierreRecaudacionMozo.objects.count(), 0)

    def assertSqlRechazado(self, sql, parametros=None):
        with self.assertRaises(DatabaseError) as contexto:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql, parametros)
        return str(contexto.exception)

    def foto_de_datos(self):
        return (
            list(CierreRecaudacionMozo.objects.values()),
            list(ImporteCierreRecaudacionMozo.objects.values()),
        )

    # COMMIT correcto

    def test_commit_con_cabecera_y_tres_importes(self):
        with transaction.atomic():
            cierre = self.crear_cierre_con_filas(
                "300.00",
                "290.00",
                [
                    (CobroCuenta.Medio.EFECTIVO, "100.00", "90.00"),
                    (CobroCuenta.Medio.TRANSFERENCIA, "100.00", "100.00"),
                    (CobroCuenta.Medio.TARJETA, "100.00", "100.00"),
                ],
            )

        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)
        self.assertEqual(cierre.importes.count(), 3)

    def test_commit_con_tres_medios_en_cero(self):
        with transaction.atomic():
            cierre = self.crear_cierre(
                cantidad_cobros=0,
                total_esperado=Decimal("0.00"),
                total_declarado=Decimal("0.00"),
                total_diferencia=Decimal("0.00"),
            )

        self.assertEqual(cierre.importes.count(), 3)
        self.assertFalse(
            cierre.importes.exclude(importe_declarado=Decimal("0.00")).exists()
        )

    # COMMIT rechazado

    def test_commit_rechaza_cabecera_sin_importes(self):
        self.assertCommitRechazado(
            lambda: self.crear_cierre(con_importes=False),
            "exactamente tres importes",
        )

    def test_commit_rechaza_uno_o_dos_importes(self):
        for cantidad in (1, 2):
            with self.subTest(importes=cantidad):
                filas = [
                    (medio, "0.00", "0.00")
                    for medio in list(CobroCuenta.Medio.values)[:cantidad]
                ]
                self.assertCommitRechazado(
                    lambda: self.crear_cierre_con_filas("0.00", "0.00", filas),
                    "exactamente tres importes",
                )

    def test_commit_rechaza_suma_esperada_inconsistente(self):
        self.assertCommitRechazado(
            lambda: self.crear_cierre_con_filas(
                "200.00",
                "200.00",
                [
                    (CobroCuenta.Medio.EFECTIVO, "100.00", "100.00"),
                    (CobroCuenta.Medio.TRANSFERENCIA, "0.00", "0.00"),
                    (CobroCuenta.Medio.TARJETA, "0.00", "0.00"),
                ],
            ),
            "importe_esperado",
        )

    def test_commit_rechaza_suma_declarada_inconsistente(self):
        self.assertCommitRechazado(
            lambda: self.crear_cierre_con_filas(
                "100.00",
                "90.00",
                [
                    (CobroCuenta.Medio.EFECTIVO, "100.00", "100.00"),
                    (CobroCuenta.Medio.TRANSFERENCIA, "0.00", "0.00"),
                    (CobroCuenta.Medio.TARJETA, "0.00", "0.00"),
                ],
            ),
            "importe_declarado",
        )

    def test_diferencias_inconsistentes_son_rechazadas(self):
        # Cabecera: lo rechaza la restricción CHECK al insertar.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.crear_cierre(
                    con_importes=False,
                    total_declarado=Decimal("900.00"),
                    total_diferencia=Decimal("0.00"),
                )
        # Importe: idem, aun dentro de una transacción con cabecera válida.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                cierre = self.crear_cierre(con_importes=False)
                self.crear_importe(
                    cierre,
                    importe_declarado=Decimal("80.00"),
                    diferencia=Decimal("0.00"),
                )

        self.assertEqual(CierreRecaudacionMozo.objects.count(), 0)
        self.assertEqual(ImporteCierreRecaudacionMozo.objects.count(), 0)

    def test_commit_rechazado_no_modifica_datos_confirmados(self):
        with transaction.atomic():
            self.crear_cierre()
        antes = self.foto_de_datos()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.crear_cierre(con_importes=False, mozo=self.otro_mozo)

        self.assertEqual(self.foto_de_datos(), antes)

    def test_rollback_de_la_creacion_inicial_no_deja_datos_parciales(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.crear_cierre()
                raise RuntimeError("falla posterior a la creación")

        self.assertEqual(CierreRecaudacionMozo.objects.count(), 0)
        self.assertEqual(ImporteCierreRecaudacionMozo.objects.count(), 0)

    # Cierre ya confirmado

    def test_importe_adicional_posterior_es_rechazado_por_sql_directo(self):
        with transaction.atomic():
            cierre = self.crear_cierre()
        antes = self.foto_de_datos()
        insertar = (
            f"INSERT INTO {self.TABLA_IMPORTE} "
            "(cierre_id, medio, importe_esperado, importe_declarado, diferencia) "
            "VALUES (%s, %s, 0, 0, 0)"
        )

        # Tres medios válidos ya existentes (unicidad), uno inexistente
        # (CHECK) y uno vacío: no cabe un cuarto importe.
        for medio in (*CobroCuenta.Medio.values, "CHEQUE", ""):
            with self.subTest(medio=medio):
                self.assertSqlRechazado(insertar, [cierre.pk, medio])

        self.assertEqual(self.foto_de_datos(), antes)

    def test_update_y_delete_sobre_cierre_confirmado_son_rechazados(self):
        with transaction.atomic():
            cierre = self.crear_cierre()
        antes = self.foto_de_datos()
        sentencias = (
            f"UPDATE {self.TABLA_CABECERA} SET observaciones = 'alterado'",
            f"DELETE FROM {self.TABLA_CABECERA}",
            f"UPDATE {self.TABLA_IMPORTE} SET importe_declarado = 1",
            f"DELETE FROM {self.TABLA_IMPORTE}",
        )

        for sql in sentencias:
            with self.subTest(sql=sql):
                self.assertIn("inmutables", self.assertSqlRechazado(sql))

        self.assertEqual(self.foto_de_datos(), antes)
        self.assertEqual(cierre.importes.count(), 3)

    def test_truncate_de_cualquiera_de_las_tablas_es_rechazado(self):
        with transaction.atomic():
            self.crear_cierre()
        antes = self.foto_de_datos()
        sentencias = (
            f"TRUNCATE TABLE {self.TABLA_IMPORTE}",
            f"TRUNCATE TABLE {self.TABLA_CABECERA} CASCADE",
            f"TRUNCATE TABLE {self.TABLA_CABECERA}, {self.TABLA_IMPORTE}",
            f"TRUNCATE TABLE {self.TABLA_CABECERA} RESTART IDENTITY CASCADE",
        )

        for sql in sentencias:
            with self.subTest(sql=sql):
                self.assertIn("inmutables", self.assertSqlRechazado(sql))

        self.assertEqual(self.foto_de_datos(), antes)


class CierreRecaudacionMozoMigracionReversibleTests(TransactionTestCase):
    objetos_sql = """
        SELECT
            (SELECT count(*) FROM pg_proc
              WHERE proname LIKE 'pedidos\\_%cierre\\_recaudacion%'),
            (SELECT count(*) FROM pg_trigger
              WHERE tgname LIKE 'pedidos\\_%cierre\\_recaudacion%')
    """

    def contar_objetos(self):
        with connection.cursor() as cursor:
            cursor.execute(self.objetos_sql)
            return cursor.fetchone()

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.migrate([("pedidos", destino)])

    def test_migracion_es_reversible_y_no_deja_objetos_propios(self):
        destinos_originales = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(destinos_originales))
        # 2 funciones (rechazo e integridad); 5 triggers (UPDATE/DELETE por
        # tabla, integridad diferida y TRUNCATE por tabla).
        self.assertEqual(self.contar_objetos(), (2, 5))

        self.migrar("0015_turno_y_cobro_turno")
        self.assertEqual(self.contar_objetos(), (0, 0))

        self.migrar("0016_cierre_recaudacion_mozo")
        self.assertEqual(self.contar_objetos(), (2, 5))


class CierreRecaudacionServicioFixtures(CierreRecaudacionMozoFixtures):
    def setUp(self):
        super().setUp()
        self.turno_anterior = self.turno
        self.turno = self.crear_turno(Turno.Tipo.TURNO_2)
        self.clave = uuid4()
        self.declarados = {
            "EFECTIVO": Decimal("0.00"),
            "TRANSFERENCIA": Decimal("0.00"),
            "TARJETA": Decimal("0.00"),
        }

    def confirmar(self, **cambios):
        datos = {
            "mozo": self.mozo,
            "confirmado_por": self.barra_user,
            "clave_idempotencia": self.clave,
            "importes_declarados": self.declarados,
        }
        datos.update(cambios)
        return confirmar_cierre_recaudacion_mozo(**datos)

    def crear_cobro_servicio(self, numero, mozo, turno, importes):
        mesa = Mesa.objects.create(numero=numero)
        cuenta = Cuenta.objects.create(
            mesa=mesa, mozo_responsable=mozo, estado=Cuenta.Estado.CERRADA,
        )
        total = sum(importes.values(), Decimal("0.00"))
        cobro = CobroCuenta.objects.create(
            cuenta=cuenta, mozo=mozo, turno=turno,
            total_cobrado=total, total_esperado=total, clave_idempotencia=uuid4(),
        )
        for medio, importe in importes.items():
            ImportePagoCuenta.objects.create(cobro=cobro, medio=medio, importe=importe)
        return cobro


class HistorialRecaudacionAPITests(CierreRecaudacionServicioFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(username="hist_admin", rol=User.Rol.ADMINISTRADOR)
        self.cocina = User.objects.create_user(username="hist_cocina", rol=User.Rol.COCINA)
        apertura = datetime(2025, 1, 2, 2, 0, tzinfo=datetime_timezone.utc)
        self.turno_anterior.fecha_apertura = apertura
        self.turno_anterior.fecha_cierre = apertura + timedelta(hours=2)
        self.turno_anterior.importe_inicial_caja = Decimal("50.00")
        self.turno_anterior.cierre_general = {
            "esperados": {"EFECTIVO": "10.00", "TRANSFERENCIA": "20.00", "TARJETA": "0.00"},
            "declarados": {"EFECTIVO": "9.00", "TRANSFERENCIA": "22.00", "TARJETA": "0.00"},
            "diferencias": {"EFECTIVO": "-1.00", "TRANSFERENCIA": "2.00", "TARJETA": "0.00"},
            "revision": "privada",
        }
        self.turno_anterior.save()
        self.cierre = self.crear_cierre(
            con_importes=False,
            turno=self.turno_anterior,
            fecha_confirmacion=apertura + timedelta(minutes=30),
            total_esperado=Decimal("1000.00"),
            total_declarado=Decimal("900.00"),
            total_diferencia=Decimal("-100.00"),
        )
        for medio, esperado, declarado in (
            ("EFECTIVO", "700.00", "600.00"),
            ("TRANSFERENCIA", "300.00", "300.00"),
            ("TARJETA", "0.00", "0.00"),
        ):
            self.crear_importe(
                self.cierre, medio=medio,
                importe_esperado=Decimal(esperado),
                importe_declarado=Decimal(declarado),
                diferencia=Decimal(declarado) - Decimal(esperado),
            )
        self.crear_cobro_servicio(
            91, self.mozo, self.turno,
            {"EFECTIVO": Decimal("10.00"), "TRANSFERENCIA": Decimal("2.00")},
        )
        self.crear_cobro_servicio(92, self.otro_mozo, self.turno, {"TARJETA": Decimal("3.00")})
        self.client.force_authenticate(self.admin)

    def test_acceso_restringido_y_solo_lectura(self):
        urls = [
            reverse("historial-turnos"),
            reverse("historial-turno", args=[self.turno_anterior.pk]),
            reverse("historial-cierres"),
            reverse("historial-cierre", args=[self.cierre.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
                for method in ("post", "put", "patch", "delete"):
                    self.assertEqual(getattr(self.client, method)(url, {}, format="json").status_code, 405)
                for user in (self.mozo, self.barra_user, self.cocina):
                    self.client.force_authenticate(user)
                    self.assertEqual(self.client.get(url).status_code, 403)
                self.client.force_authenticate(None)
                self.assertIn(self.client.get(url).status_code, (401, 403))
                self.client.force_authenticate(self.admin)
        self.cierre.refresh_from_db()
        self.assertEqual(self.cierre.total_declarado, Decimal("900.00"))

    def test_cierre_y_turno_cerrado_conservan_datos_historicos(self):
        cierre = self.client.get(reverse("historial-cierre", args=[self.cierre.pk])).data
        self.assertEqual(cierre["estado"], "CONFIRMADO")
        self.assertEqual(cierre["cantidad_cobros"], 2)
        self.assertEqual(cierre["total_esperado"], "1000.00")
        self.assertEqual(cierre["total_declarado"], "900.00")
        self.assertEqual(cierre["total_diferencia"], "-100.00")
        importes = {item["medio"]: item for item in cierre["importes"]}
        self.assertEqual(set(importes), set(CobroCuenta.Medio.values))
        self.assertEqual(importes["EFECTIVO"]["diferencia"], "-100.00")
        self.assertEqual(importes["TRANSFERENCIA"]["importe_esperado"], "300.00")
        self.assertEqual(importes["TRANSFERENCIA"]["importe_declarado"], "300.00")
        self.assertEqual(importes["TARJETA"]["importe_declarado"], "0.00")
        turno = self.client.get(reverse("historial-turno", args=[self.turno_anterior.pk])).data
        self.assertEqual(turno["importe_inicial_caja"], "50.00")
        self.assertEqual(turno["cantidad_cierres"], 1)
        self.assertFalse(turno["recaudacion"]["parcial"])
        self.assertEqual(turno["recaudacion"]["totales"]["declarados"], "31.00")
        self.assertEqual(turno["recaudacion"]["totales"]["diferencias"], "1.00")
        self.assertEqual(turno["recaudacion"]["esperados"]["TRANSFERENCIA"], "20.00")
        self.assertNotIn("revision", turno["recaudacion"])
        self.assertEqual(turno["cierres"][0]["id"], self.cierre.pk)

    def test_turno_abierto_muestra_parciales_sin_duplicar_cobros(self):
        self.crear_cierre(turno=self.turno, total_declarado=Decimal("900.00"),
                          total_diferencia=Decimal("-100.00"))
        turno = self.client.get(reverse("historial-turno", args=[self.turno.pk])).data
        self.assertTrue(turno["recaudacion"]["parcial"])
        self.assertEqual(turno["recaudacion"]["esperados"],
                         {"EFECTIVO": "10.00", "TRANSFERENCIA": "2.00", "TARJETA": "3.00"})
        self.assertEqual(turno["recaudacion"]["totales"]["esperados"], "15.00")
        self.assertEqual(turno["recaudacion"]["totales"]["declarados"], "900.00")
        self.assertEqual(turno["mozos_sin_cierre"][0]["mozo_id"], self.otro_mozo.pk)
        self.assertEqual(turno["mozos_sin_cierre"][0]["cantidad_cobros"], 1)
        self.assertEqual(turno["cantidad_cierres"], 1)

    def test_turno_antiguo_sin_resumen_no_se_reconstruye(self):
        self.turno_anterior.cierre_general = None
        self.turno_anterior.save(update_fields=["cierre_general"])
        response = self.client.get(reverse("historial-turno", args=[self.turno_anterior.pk]))
        self.assertIsNone(response.data["recaudacion"])
        self.assertEqual(len(response.data["cierres"]), 1)

    def test_filtros_de_fecha_local_turno_mozo_y_estado(self):
        filtros = {"desde": "2025-01-01", "hasta": "2025-01-01",
                   "turno": self.turno_anterior.pk, "mozo": self.mozo.pk}
        response = self.client.get(reverse("historial-cierres"), filtros)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], self.cierre.pk)
        response = self.client.get(reverse("historial-cierres"), {**filtros, "mozo": self.otro_mozo.pk})
        self.assertEqual(response.data["count"], 0)
        response = self.client.get(reverse("historial-turnos"), {
            "desde": "2025-01-01", "hasta": "2025-01-01", "estado": "CERRADO",
        })
        self.assertEqual([item["id"] for item in response.data["results"]], [self.turno_anterior.pk])
        self.assertEqual(self.client.get(reverse("historial-turnos"), {"estado": "ABIERTO"}).data["count"], 1)
        self.assertEqual(self.client.get(reverse("historial-cierres"), {
            "desde": "2025-01-02", "hasta": "2025-01-01",
        }).status_code, 400)
        self.assertEqual(self.client.get(reverse("historial-turnos"), {"turno": "invalido"}).status_code, 400)

    def test_fecha_de_apertura_y_tipo_con_turno_que_cruza_medianoche(self):
        segundo = self.crear_turno(Turno.Tipo.TURNO_1, cerrado=True)
        segundo.fecha_apertura = self.turno_anterior.fecha_apertura + timedelta(minutes=10)
        segundo.save(update_fields=["fecha_apertura"])
        tarde = self.crear_turno(Turno.Tipo.TURNO_2, cerrado=True)
        tarde.fecha_apertura = self.turno_anterior.fecha_apertura + timedelta(minutes=20)
        tarde.save(update_fields=["fecha_apertura"])
        cierre = self.crear_cierre(
            turno=self.turno_anterior, mozo=self.otro_mozo,
            fecha_confirmacion=self.turno_anterior.fecha_apertura + timedelta(hours=2),
        )
        filtros = {"desde": "2025-01-01", "hasta": "2025-01-01"}
        manana = self.client.get(reverse("historial-turnos"), {**filtros, "tipo_turno": "TURNO_1"})
        self.assertEqual({row["id"] for row in manana.data["results"]},
                         {self.turno_anterior.pk, segundo.pk})
        noche = self.client.get(reverse("historial-turnos"), {**filtros, "tipo_turno": "TURNO_2"})
        self.assertEqual([row["id"] for row in noche.data["results"]], [tarde.pk])
        detalle = self.client.get(reverse("historial-turno", args=[self.turno_anterior.pk])).data
        self.assertEqual({item["id"] for item in detalle["cierres"]}, {self.cierre.pk, cierre.pk})
        self.assertEqual(detalle["recaudacion"]["totales"]["declarados"], "31.00")
        dia_siguiente = self.client.get(reverse("historial-turnos"), {
            "desde": "2025-01-02", "hasta": "2025-01-02", "tipo_turno": "TURNO_1",
        })
        self.assertNotIn(self.turno_anterior.pk, [row["id"] for row in dia_siguiente.data["results"]])
        self.assertEqual(self.client.get(reverse("historial-turnos"), {
            "tipo_turno": "1",
        }).status_code, 400)

    def test_paginacion_independiente_por_tipo_en_la_misma_fecha(self):
        for _ in range(21):
            turno = self.crear_turno(Turno.Tipo.TURNO_1, cerrado=True)
            turno.fecha_apertura = self.turno_anterior.fecha_apertura
            turno.save(update_fields=["fecha_apertura"])
        filtros = {"desde": "2025-01-01", "hasta": "2025-01-01", "tipo_turno": "TURNO_1"}
        first = self.client.get(reverse("historial-turnos"), filtros).data
        second = self.client.get(reverse("historial-turnos"), {**filtros, "page": 2}).data
        self.assertEqual(first["count"], 22)
        self.assertEqual(len(first["results"]), 20)
        self.assertEqual(len(second["results"]), 2)
        ids = [row["id"] for row in first["results"] + second["results"]]
        self.assertEqual(len(set(ids)), 22)
        self.assertTrue(all(row["tipo_turno"] == "TURNO_1"
                            for row in first["results"] + second["results"]))
        otro_tipo = self.client.get(reverse("historial-turnos"), {
            **filtros, "tipo_turno": "TURNO_2",
        }).data
        self.assertEqual(otro_tipo["count"], 0)

    def test_paginacion_y_orden_descendente(self):
        for _ in range(21):
            self.crear_turno(Turno.Tipo.TURNO_1, cerrado=True)
        first = self.client.get(reverse("historial-turnos"))
        self.assertEqual(first.data["count"], 23)
        self.assertEqual(len(first.data["results"]), 20)
        self.assertIsNotNone(first.data["next"])
        second = self.client.get(reverse("historial-turnos"), {"page": 2})
        self.assertEqual(len(second.data["results"]), 3)
        self.assertIsNotNone(second.data["previous"])
        ids = [row["id"] for row in first.data["results"] + second.data["results"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[-1], self.turno_anterior.pk)

    def test_paginacion_de_cierres_y_consultas_acotadas(self):
        for _ in range(21):
            turno = self.crear_turno(Turno.Tipo.TURNO_1, cerrado=True)
            self.crear_cierre(turno=turno)
        with self.assertNumQueries(3):
            first = self.client.get(reverse("historial-cierres"))
        self.assertEqual(first.data["count"], 22)
        self.assertEqual(len(first.data["results"]), 20)
        self.assertIsNotNone(first.data["next"])
        second = self.client.get(reverse("historial-cierres"), {"page": 2})
        self.assertEqual(len(second.data["results"]), 2)
        self.assertIsNotNone(second.data["previous"])
        ids = [row["id"] for row in first.data["results"] + second.data["results"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[-1], self.cierre.pk)


class CierreRecaudacionServicioTests(CierreRecaudacionServicioFixtures, TestCase):
    def test_importes_reales_aislados_por_mozo_y_turno_y_diferencias(self):
        self.crear_cobro_servicio(201, self.mozo, self.turno, {
            "EFECTIVO": Decimal("70.00"), "TARJETA": Decimal("30.00"),
        })
        self.crear_cobro_servicio(202, self.mozo, self.turno, {
            "TRANSFERENCIA": Decimal("20.00"),
        })
        self.crear_cobro_servicio(203, self.otro_mozo, self.turno, {
            "EFECTIVO": Decimal("999.00"),
        })
        self.crear_cobro_servicio(204, self.mozo, self.turno_anterior, {
            "EFECTIVO": Decimal("999.00"),
        })
        self.crear_cobro_servicio(205, self.mozo, None, {
            "EFECTIVO": Decimal("999.00"),
        })
        cierre = self.confirmar(importes_declarados={
            "EFECTIVO": "60.00", "TRANSFERENCIA": "25.00", "TARJETA": "30.00",
        })
        self.assertEqual(cierre.cantidad_cobros, 2)
        self.assertEqual(
            (cierre.total_esperado, cierre.total_declarado, cierre.total_diferencia),
            (Decimal("120.00"), Decimal("115.00"), Decimal("-5.00")),
        )
        self.assertEqual(
            {i.medio: (i.importe_esperado, i.importe_declarado, i.diferencia)
             for i in cierre.importes.all()},
            {
                "EFECTIVO": (Decimal("70"), Decimal("60"), Decimal("-10")),
                "TRANSFERENCIA": (Decimal("20"), Decimal("25"), Decimal("5")),
                "TARJETA": (Decimal("30"), Decimal("30"), Decimal("0")),
            },
        )
        self.assertEqual(cierre.observaciones, "")

    def test_sin_actividad_no_crea_cierre_automaticamente_y_admite_ceros(self):
        self.assertFalse(CierreRecaudacionMozo.objects.exists())
        cierre = self.confirmar()
        self.assertEqual(cierre.cantidad_cobros, 0)
        self.assertEqual(cierre.total_esperado, 0)
        self.assertEqual(cierre.total_declarado, 0)
        self.assertEqual(cierre.importes.count(), 3)

    def test_cobro_en_cero_cuenta_y_sobrante_no_exige_observacion(self):
        self.crear_cobro_servicio(208, self.mozo, self.turno, {})
        cierre = self.confirmar(importes_declarados={
            **self.declarados, "EFECTIVO": "5.00",
        })
        self.assertEqual(cierre.cantidad_cobros, 1)
        self.assertEqual(cierre.total_diferencia, Decimal("5.00"))
        self.assertEqual(cierre.observaciones, "")

    def test_rechaza_cuentas_abiertas_solo_del_mozo(self):
        mesa = Mesa.objects.create(numero=206)
        cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=self.mozo)
        with self.assertRaises(CierreRecaudacionConflict):
            self.confirmar()
        self.assertFalse(CierreRecaudacionMozo.objects.exists())
        cuenta.mozo_responsable = self.otro_mozo
        cuenta.save(update_fields=["mozo_responsable"])
        self.assertIsNotNone(self.confirmar())

    def test_rechaza_cuenta_cerrada_sin_cobro(self):
        mesa = Mesa.objects.create(numero=211)
        Cuenta.objects.create(
            mesa=mesa, mozo_responsable=self.mozo, estado=Cuenta.Estado.CERRADA,
        )
        with self.assertRaises(CierreRecaudacionConflict):
            self.confirmar()
        self.assertFalse(CierreRecaudacionMozo.objects.exists())

    def test_idempotencia_conflictos_y_reintento_con_turno_cerrado(self):
        cierre = self.confirmar()
        self.turno.estado = Turno.Estado.CERRADO
        self.turno.fecha_cierre = timezone.now()
        self.turno.cerrado_por = self.barra_user
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])
        self.assertEqual(self.confirmar().pk, cierre.pk)
        with self.assertRaises(CierreRecaudacionConflict):
            self.confirmar(observaciones="Cambio")
        with self.assertRaises(CierreRecaudacionConflict):
            self.confirmar(importes_declarados={
                **self.declarados, "EFECTIVO": "1.00",
            })
        with self.assertRaises(CierreRecaudacionConflict):
            self.confirmar(mozo=self.otro_mozo)

    def test_nueva_clave_no_duplica_cierre(self):
        self.confirmar()
        with self.assertRaises(CierreRecaudacionConflict):
            self.confirmar(clave_idempotencia=uuid4())
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)

    def test_rechaza_datos_invalidos_y_roles_incorrectos(self):
        for importes in [
            {}, {**self.declarados, "OTRO": 0},
            {**self.declarados, "EFECTIVO": "-0.01"},
            {**self.declarados, "EFECTIVO": "0.001"},
            {**self.declarados, "EFECTIVO": "NaN"},
            {**self.declarados, "EFECTIVO": "10000000000.00"},
        ]:
            with self.subTest(importes=importes), self.assertRaises(ValidationError):
                self.confirmar(importes_declarados=importes)
        with self.assertRaises(ValidationError):
            self.confirmar(mozo=self.barra_user)
        with self.assertRaises(ValidationError):
            self.confirmar(confirmado_por=self.mozo)
        with self.assertRaises(ValidationError):
            self.confirmar(clave_idempotencia="invalida")
        self.assertFalse(CierreRecaudacionMozo.objects.exists())

    def test_sin_turno_abierto_rechaza_cierre_nuevo(self):
        self.turno.estado = Turno.Estado.CERRADO
        self.turno.fecha_cierre = timezone.now()
        self.turno.cerrado_por = self.barra_user
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])
        with self.assertRaises(CierreRecaudacionConflict):
            self.confirmar()

    def test_error_al_insertar_importes_revierte_cabecera(self):
        with patch.object(
            ImporteCierreRecaudacionMozo.objects, "bulk_create",
            side_effect=RuntimeError("error de inserción"),
        ):
            with self.assertRaises(RuntimeError):
                self.confirmar()
        self.assertFalse(CierreRecaudacionMozo.objects.exists())

    def test_cierre_impide_asignar_una_cuenta_nueva_al_mozo(self):
        from .serializers import crear_pedido_para_cuenta
        from rest_framework.exceptions import ValidationError as DRFValidationError

        self.confirmar()
        mesa = Mesa.objects.create(numero=207)
        cuenta = Cuenta.objects.create(mesa=mesa)
        with self.assertRaises(DRFValidationError), transaction.atomic():
            mesa = Mesa.objects.select_for_update().get(pk=mesa.pk)
            cuenta = Cuenta.objects.select_for_update().get(pk=cuenta.pk)
            crear_pedido_para_cuenta(cuenta, mesa, [], self.mozo)
        cuenta.refresh_from_db()
        self.assertIsNone(cuenta.mozo_responsable_id)

    def test_cierre_impide_cobro_posterior(self):
        self.confirmar()
        mesa = Mesa.objects.create(numero=209)
        cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=self.mozo)
        client = APIClient()
        client.force_authenticate(user=self.mozo)
        response = client.post(
            reverse("cuenta-cobrar", args=[cuenta.pk]),
            {"clave_idempotencia": str(uuid4()), "total_esperado": "0.00", "importes": []},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(CobroCuenta.objects.filter(cuenta=cuenta).exists())
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.estado, Cuenta.Estado.ABIERTA)


class CierreRecaudacionServicioConcurrenteTests(
    CierreRecaudacionServicioFixtures, TransactionTestCase,
):
    @skipUnlessDBFeature("has_select_for_update")
    def test_dos_confirmaciones_concurrentes_son_idempotentes(self):
        barrier = Barrier(2)
        resultados = []
        errores = []

        def confirmar():
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                resultados.append(self.confirmar().pk)
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [Thread(target=confirmar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=15)
        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(errores, [])
        self.assertEqual(len(resultados), 2)
        self.assertEqual(len(set(resultados)), 1)
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)
        self.assertEqual(ImporteCierreRecaudacionMozo.objects.count(), 3)

    @skipUnlessDBFeature("has_select_for_update")
    def test_asignacion_concurrente_bloquea_cierre_con_cuenta_abierta(self):
        from .serializers import crear_pedido_para_cuenta
        from .services import turno_abierto_bloqueado

        mesa = Mesa.objects.create(numero=210)
        cuenta = Cuenta.objects.create(mesa=mesa)
        categoria = Categoria.objects.create(nombre="Cierre servicio")
        producto = Producto.objects.create(
            nombre="Producto cierre", precio=Decimal("10.00"),
            categoria=categoria, sector_destino=self.barra_user.sector,
        )
        turno_bloqueado = Event()
        liberar = Event()
        inicio_cierre = Event()
        errores = []
        resultados = []

        def esperar_con_turno_bloqueado():
            turno = turno_abierto_bloqueado()
            turno_bloqueado.set()
            if not liberar.wait(timeout=10):
                raise TimeoutError("No se liberó la asignación.")
            return turno

        def asignar():
            close_old_connections()
            try:
                with transaction.atomic():
                    mesa_bloqueada = Mesa.objects.select_for_update().get(pk=mesa.pk)
                    cuenta_bloqueada = Cuenta.objects.select_for_update().get(pk=cuenta.pk)
                    crear_pedido_para_cuenta(
                        cuenta_bloqueada, mesa_bloqueada,
                        [{"producto": producto, "cantidad": 1}], self.mozo,
                    )
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        def cerrar():
            close_old_connections()
            try:
                inicio_cierre.set()
                self.confirmar()
                resultados.append("confirmado")
            except CierreRecaudacionConflict:
                resultados.append("cuenta abierta")
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        with patch("pedidos.serializers.turno_abierto_bloqueado", esperar_con_turno_bloqueado):
            hilo_asignar = Thread(target=asignar)
            hilo_cerrar = Thread(target=cerrar)
            hilo_asignar.start()
            try:
                self.assertTrue(turno_bloqueado.wait(timeout=5))
                hilo_cerrar.start()
                self.assertTrue(inicio_cierre.wait(timeout=5))
            finally:
                liberar.set()
                hilo_asignar.join(timeout=15)
                if hilo_cerrar.ident is not None:
                    hilo_cerrar.join(timeout=15)
        self.assertFalse(hilo_asignar.is_alive())
        self.assertFalse(hilo_cerrar.is_alive())
        self.assertEqual(errores, [])
        self.assertEqual(resultados, ["cuenta abierta"])
        self.assertFalse(CierreRecaudacionMozo.objects.exists())


class CierreGeneralConcurrenteTests(CierreRecaudacionServicioFixtures, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_creacion_de_cuenta_concurrente_bloquea_el_cierre(self):
        mesa = Mesa.objects.create(numero=900)
        revision = resumen_cierre_general(self.turno)["revision"]
        inicio = Event()
        terminado = Event()
        resultados = []

        def cerrar():
            close_old_connections()
            try:
                inicio.set()
                confirmar_cierre_general(
                    turno_id=self.turno.pk, confirmado_por=self.barra_user,
                    revision=revision,
                )
                resultados.append("cerrado")
            except CierreRecaudacionConflict:
                resultados.append("pendiente")
            except Exception as exc:
                resultados.append(exc)
            finally:
                close_old_connections()
                terminado.set()

        hilo = Thread(target=cerrar)
        try:
            with transaction.atomic():
                Mesa.objects.select_for_update().get(pk=mesa.pk)
                hilo.start()
                self.assertTrue(inicio.wait(timeout=5))
                self.assertFalse(terminado.wait(timeout=0.5))
                Cuenta.objects.create(mesa=mesa)
        finally:
            hilo.join(timeout=15)
        self.assertFalse(hilo.is_alive())
        self.assertEqual(resultados, ["pendiente"])
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.ABIERTO)

    @skipUnlessDBFeature("has_select_for_update")
    def test_confirmaciones_concurrentes_son_idempotentes(self):
        revision = resumen_cierre_general(self.turno)["revision"]
        barrier = Barrier(2)
        resultados = []
        errores = []

        def cerrar():
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                turno = confirmar_cierre_general(
                    turno_id=self.turno.pk, confirmado_por=self.barra_user, revision=revision,
                )
                resultados.append(turno.cierre_general)
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [Thread(target=cerrar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=15)
        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(errores, [])
        self.assertEqual(len(resultados), 2)
        self.assertEqual(resultados[0], resultados[1])
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.cierre_general, resultados[0])

    @skipUnlessDBFeature("has_select_for_update")
    def test_confirmacion_individual_concurrente_exige_revision_actualizada(self):
        self.crear_cobro_servicio(
            912, self.mozo, self.turno, {"EFECTIVO": Decimal("10.00")},
        )
        revision = resumen_cierre_general(self.turno)["revision"]
        inicio = Event()
        terminado = Event()
        resultados = []

        def cerrar():
            close_old_connections()
            try:
                inicio.set()
                confirmar_cierre_general(
                    turno_id=self.turno.pk, confirmado_por=self.barra_user, revision=revision,
                )
                resultados.append("cerrado")
            except CierreRecaudacionConflict:
                resultados.append("revision desactualizada")
            finally:
                close_old_connections()
                terminado.set()

        hilo = Thread(target=cerrar)
        try:
            with transaction.atomic():
                Turno.objects.select_for_update().get(pk=self.turno.pk)
                hilo.start()
                self.assertTrue(inicio.wait(timeout=5))
                self.assertFalse(terminado.wait(timeout=0.5))
                self.confirmar(importes_declarados={
                    **self.declarados, "EFECTIVO": Decimal("9.00"),
                })
        finally:
            hilo.join(timeout=15)
        self.assertFalse(hilo.is_alive())
        self.assertEqual(resultados, ["revision desactualizada"])
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.ABIERTO)


class CierreGeneralAPITests(CierreRecaudacionServicioFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.barra_user)
        self.url = reverse("turno-cierre-general", kwargs={"pk": self.turno.pk})
    def post(self, revision=None):
        if revision is None:
            revision = self.client.get(self.url).data["resumen"]["revision"]
        return self.client.post(self.url, {"revision": revision}, format="json")

    def test_consolida_mozos_y_diferencias_sin_duplicar_cobros(self):
        self.turno.importe_inicial_caja = Decimal("500.00")
        self.turno.save(update_fields=["importe_inicial_caja"])
        self.crear_cobro_servicio(901, self.mozo, self.turno, {
            "EFECTIVO": Decimal("70.00"),
            "TRANSFERENCIA": Decimal("20.00"),
            "TARJETA": Decimal("10.00"),
        })
        self.crear_cobro_servicio(908, self.otro_mozo, self.turno, {
            "EFECTIVO": Decimal("5.00"), "TARJETA": Decimal("25.00"),
        })
        self.crear_cobro_servicio(909, self.mozo, self.turno_anterior, {
            "EFECTIVO": Decimal("999.00"),
        })
        individual = self.confirmar(importes_declarados={
            "EFECTIVO": Decimal("69.00"),
            "TRANSFERENCIA": Decimal("20.00"),
            "TARJETA": Decimal("10.00"),
        })
        otro = self.confirmar(
            mozo=self.otro_mozo, clave_idempotencia=uuid4(), importes_declarados={
                "EFECTIVO": Decimal("4.00"),
                "TRANSFERENCIA": Decimal("0.00"),
                "TARJETA": Decimal("26.00"),
            },
        )
        individual_antes = list(individual.importes.values_list(
            "medio", "importe_esperado", "importe_declarado", "diferencia"
        ).order_by("medio"))
        otro_antes = list(otro.importes.values_list(
            "medio", "importe_esperado", "importe_declarado", "diferencia"
        ).order_by("medio"))
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.ABIERTO)
        esperados = {"EFECTIVO": "75.00", "TRANSFERENCIA": "20.00", "TARJETA": "35.00"}
        declarados = {"EFECTIVO": "73.00", "TRANSFERENCIA": "20.00", "TARJETA": "36.00"}
        resumen = self.client.get(self.url).data["resumen"]
        self.assertEqual(resumen["esperados"], esperados)
        self.assertEqual(resumen["declarados"], declarados)
        self.assertEqual(self.client.post(reverse("turno-abrir"), {
            "tipo_turno": "TURNO_1", "importe_inicial_caja": "0",
            "clave_idempotencia": str(uuid4()),
        }, format="json").status_code, 409)

        respuesta = self.post(resumen["revision"])
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["cierre"]["esperados"], esperados)
        self.assertEqual(respuesta.data["cierre"]["declarados"], declarados)
        self.assertEqual(respuesta.data["cierre"]["diferencias"], {
            "EFECTIVO": "-2.00", "TRANSFERENCIA": "0.00", "TARJETA": "1.00",
        })
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.CERRADO)
        self.assertEqual(self.turno.cerrado_por, self.barra_user)
        self.assertEqual(self.turno.cierre_general, respuesta.data["cierre"])
        self.assertEqual(individual_antes, list(individual.importes.values_list(
            "medio", "importe_esperado", "importe_declarado", "diferencia"
        ).order_by("medio")))
        self.assertEqual(otro_antes, list(otro.importes.values_list(
            "medio", "importe_esperado", "importe_declarado", "diferencia"
        ).order_by("medio")))
        self.assertEqual(self.post(resumen["revision"]).status_code, 200)
        self.assertEqual(self.post("0" * 64).status_code, 409)
        self.assertEqual(self.client.post(reverse("turno-abrir"), {
            "tipo_turno": "TURNO_1", "importe_inicial_caja": "0",
            "clave_idempotencia": str(uuid4()),
        }, format="json").status_code, 201)

    def test_bloquea_mozos_con_cobros_y_cuentas_sin_responsable(self):
        self.crear_cobro_servicio(902, self.mozo, self.turno, {"EFECTIVO": Decimal("1.00")})
        cuenta = Cuenta.objects.create(mesa=Mesa.objects.create(numero=903))
        resumen = self.client.get(self.url).data["resumen"]
        self.assertEqual(resumen["mozos_pendientes"][0]["id"], self.mozo.pk)
        self.assertEqual(resumen["cuentas_pendientes"][0]["id"], cuenta.pk)
        self.assertIsNone(resumen["cuentas_pendientes"][0]["mozo"])
        self.assertEqual(self.post().status_code, 409)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.ABIERTO)

    def test_bloquea_cuenta_cerrada_sin_cobro(self):
        Cuenta.objects.create(
            mesa=Mesa.objects.create(numero=904), estado=Cuenta.Estado.CERRADA,
        )
        self.assertEqual(self.post().status_code, 409)

    def test_bloquea_cuenta_abierta_aunque_tenga_cobro(self):
        cobro = self.crear_cobro_servicio(
            905, self.mozo, self.turno, {"EFECTIVO": Decimal("1.00")},
        )
        self.confirmar()
        Cuenta.objects.filter(pk=cobro.cuenta_id).update(estado=Cuenta.Estado.ABIERTA)
        resumen = self.client.get(self.url).data["resumen"]
        self.assertEqual(resumen["cuentas_pendientes"][0]["id"], cobro.cuenta_id)
        self.assertEqual(self.post().status_code, 409)

    def test_un_mozo_confirmado_no_sustituye_al_otro_con_cobro_cero(self):
        self.crear_cobro_servicio(
            906, self.mozo, self.turno, {"EFECTIVO": Decimal("1.00")},
        )
        self.crear_cobro_servicio(907, self.otro_mozo, self.turno, {})
        self.confirmar()
        resumen = self.client.get(self.url).data["resumen"]
        self.assertEqual(
            [mozo["id"] for mozo in resumen["mozos_pendientes"]],
            [self.otro_mozo.pk],
        )
        self.assertEqual(self.post().status_code, 409)

    def test_sin_actividad_no_exige_cierre_individual(self):
        self.assertEqual(self.post().status_code, 200)
        self.assertFalse(CierreRecaudacionMozo.objects.filter(turno=self.turno).exists())

    def test_rechaza_importes_manuales_y_recaudacion_desactualizada(self):
        revision = self.client.get(self.url).data["resumen"]["revision"]
        self.assertEqual(self.client.post(self.url, {
            "revision": revision, "importes_declarados": {"EFECTIVO": "1"},
        }, format="json").status_code, 400)
        self.assertEqual(self.client.post(self.url, {}, format="json").status_code, 400)
        self.crear_cobro_servicio(910, self.mozo, self.turno, {"EFECTIVO": Decimal("1.00")})
        self.confirmar()
        self.assertEqual(self.post(revision).status_code, 409)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.ABIERTO)

    def test_cierre_anterior_no_se_modifica_al_reintentar(self):
        original = {
            "esperados": {"EFECTIVO": "10.00"},
            "declarados": {"EFECTIVO": "9.00"},
            "diferencias": {"EFECTIVO": "-1.00"},
        }
        self.turno_anterior.cierre_general = original
        self.turno_anterior.save(update_fields=["cierre_general"])
        url = reverse("turno-cierre-general", kwargs={"pk": self.turno_anterior.pk})
        response = self.client.post(url, {"revision": "0" * 64}, format="json")
        self.assertEqual(response.status_code, 200)
        self.turno_anterior.refresh_from_db()
        self.assertEqual(self.turno_anterior.cierre_general, original)

    def test_carga_de_barra_en_cuenta_de_mozo_no_se_suma_dos_veces(self):
        mesa = Mesa.objects.create(numero=911)
        cuenta = Cuenta.objects.create(mesa=mesa, mozo_responsable=self.mozo)
        Pedido.objects.create(
            mesa=mesa, cuenta=cuenta, mozo=self.mozo, creado_por=self.barra_user,
        )
        cobro = CobroCuenta.objects.create(
            cuenta=cuenta, mozo=self.mozo, turno=self.turno,
            total_cobrado=Decimal("10.00"), total_esperado=Decimal("10.00"),
            clave_idempotencia=uuid4(),
        )
        ImportePagoCuenta.objects.create(cobro=cobro, medio="TARJETA", importe=Decimal("10.00"))
        cuenta.cerrar()
        self.confirmar(importes_declarados={**self.declarados, "TARJETA": Decimal("9.00")})
        resumen = self.client.get(self.url).data["resumen"]
        self.assertEqual(resumen["esperados"]["TARJETA"], "10.00")
        self.assertEqual(resumen["declarados"]["TARJETA"], "9.00")
        cierre = self.post(resumen["revision"]).data["cierre"]
        self.assertEqual(cierre["declarados"]["TARJETA"], "9.00")
        self.assertEqual(cierre["diferencias"]["TARJETA"], "-1.00")

    def test_solo_barra_del_sector_puede_consultar_y_cerrar(self):
        for usuario in [self.mozo, self.otro_mozo]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                self.assertEqual(self.client.get(self.url).status_code, 403)
                self.assertEqual(self.post("0" * 64).status_code, 403)


class CierreRecaudacionMozoAPITests(
    CierreRecaudacionServicioFixtures,
    APITestCase,
):
    def setUp(self):
        super().setUp()
        self.barra_sector_incorrecto = User.objects.create_user(
            username="cierre_api_barra_incorrecto",
            password="clave-de-prueba",
            rol=User.Rol.BARRA,
            sector=self.mozo.sector,
        )
        self.cocina = User.objects.create_user(
            username="cierre_api_cocina",
            password="clave-de-prueba",
            rol=User.Rol.COCINA,
            sector=self.mozo.sector,
        )
        self.administrador = User.objects.create_user(
            username="cierre_api_admin",
            password="clave-de-prueba",
            rol=User.Rol.ADMINISTRADOR,
        )
        self.url = reverse("turno-recaudacion-mozo")
        self.client.force_authenticate(user=self.barra_user)

    def payload(self, **cambios):
        datos = {
            "mozo_id": self.mozo.pk,
            "clave_idempotencia": str(uuid4()),
            "importes_declarados": {
                medio: "0.00" for medio in CobroCuenta.Medio.values
            },
        }
        datos.update(cambios)
        return datos

    def test_consulta_individual_calcula_importes_solo_del_mozo_y_turno(self):
        self.crear_cobro_servicio(
            220,
            self.mozo,
            self.turno,
            {"EFECTIVO": Decimal("70.00")},
        )
        self.crear_cobro_servicio(
            221,
            self.mozo,
            self.turno,
            {"TARJETA": Decimal("30.00")},
        )
        self.crear_cobro_servicio(
            222,
            self.otro_mozo,
            self.turno,
            {"EFECTIVO": Decimal("900.00")},
        )
        self.crear_cobro_servicio(
            223,
            self.mozo,
            self.turno_anterior,
            {"EFECTIVO": Decimal("800.00")},
        )

        response = self.client.get(self.url, {"mozo_id": self.mozo.pk})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["turno"]["id"], self.turno.pk)
        self.assertEqual(response.data["mozo"]["mozo"]["id"], self.mozo.pk)
        self.assertEqual(response.data["mozo"]["cantidad_cobros"], 2)
        self.assertEqual(response.data["mozo"]["estado_cierre"], "PENDIENTE")
        self.assertTrue(response.data["mozo"]["requiere_cierre"])
        self.assertEqual(response.data["mozo"]["total_esperado"], "100.00")
        importes = {
            importe["medio"]: importe
            for importe in response.data["mozo"]["importes"]
        }
        self.assertEqual(importes["EFECTIVO"]["importe_esperado"], "70.00")
        self.assertEqual(importes["TRANSFERENCIA"]["importe_esperado"], "0.00")
        self.assertEqual(importes["TARJETA"]["importe_esperado"], "30.00")
        self.assertIsNone(importes["EFECTIVO"]["importe_declarado"])

    def test_listado_incluye_mozos_con_recaudacion_o_cuentas_pendientes(self):
        self.crear_cobro_servicio(
            224,
            self.mozo,
            self.turno,
            {"EFECTIVO": Decimal("25.00")},
        )
        Cuenta.objects.create(
            mesa=Mesa.objects.create(numero=225),
            mozo_responsable=self.otro_mozo,
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        mozos = {
            item["mozo"]["id"]: item
            for item in response.data["mozos"]
        }
        self.assertEqual(set(mozos), {self.mozo.pk, self.otro_mozo.pk})
        self.assertEqual(mozos[self.otro_mozo.pk]["estado_cierre"], "BLOQUEADO")
        self.assertTrue(mozos[self.otro_mozo.pk]["tiene_cuentas_pendientes"])

    def test_confirmacion_devuelve_totales_y_diferencias_calculados(self):
        self.crear_cobro_servicio(
            226,
            self.mozo,
            self.turno,
            {
                "EFECTIVO": Decimal("80.00"),
                "TARJETA": Decimal("20.00"),
            },
        )
        response = self.client.post(
            self.url,
            self.payload(
                importes_declarados={
                    "EFECTIVO": "70.00",
                    "TRANSFERENCIA": "10.00",
                    "TARJETA": "30.00",
                }
            ),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        cierre = response.data["mozo"]
        self.assertEqual(cierre["estado_cierre"], "CONFIRMADO")
        self.assertFalse(cierre["requiere_cierre"])
        self.assertEqual(cierre["total_esperado"], "100.00")
        self.assertEqual(cierre["total_declarado"], "110.00")
        self.assertEqual(cierre["total_diferencia"], "10.00")
        importes = {item["medio"]: item for item in cierre["importes"]}
        self.assertEqual(importes["EFECTIVO"]["diferencia"], "-10.00")
        self.assertEqual(importes["TRANSFERENCIA"]["diferencia"], "10.00")
        self.assertEqual(importes["TARJETA"]["diferencia"], "10.00")
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)

    def test_mozos_sin_actividad_no_requieren_cierre_y_pueden_confirmar_ceros(self):
        consulta = self.client.get(self.url, {"mozo_id": self.mozo.pk})

        self.assertEqual(consulta.status_code, status.HTTP_200_OK)
        self.assertEqual(
            consulta.data["mozo"]["estado_cierre"],
            "NO_REQUIERE_CIERRE",
        )
        self.assertFalse(consulta.data["mozo"]["requiere_cierre"])
        confirmacion = self.client.post(
            self.url,
            self.payload(),
            format="json",
        )
        self.assertEqual(confirmacion.status_code, status.HTTP_200_OK)
        self.assertEqual(confirmacion.data["mozo"]["cantidad_cobros"], 0)
        self.assertEqual(confirmacion.data["mozo"]["total_esperado"], "0.00")
        self.assertEqual(confirmacion.data["mozo"]["total_declarado"], "0.00")

    def test_consulta_historica_devuelve_cierre_confirmado_sin_modificarlo(self):
        cierre = self.confirmar(
            importes_declarados={
                "EFECTIVO": Decimal("12.00"),
                "TRANSFERENCIA": Decimal("0.00"),
                "TARJETA": Decimal("0.00"),
            }
        )
        self.turno.estado = Turno.Estado.CERRADO
        self.turno.fecha_cierre = timezone.now()
        self.turno.cerrado_por = self.barra_user
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])
        self.crear_turno(Turno.Tipo.TURNO_1)

        response = self.client.get(
            self.url,
            {"mozo_id": self.mozo.pk, "turno_id": self.turno.pk},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["turno"]["id"], self.turno.pk)
        self.assertEqual(response.data["turno"]["estado"], "CERRADO")
        self.assertEqual(response.data["mozo"]["cierre_id"], cierre.pk)
        self.assertEqual(response.data["mozo"]["total_declarado"], "12.00")
        cierre.refresh_from_db()
        self.assertEqual(cierre.total_declarado, Decimal("12.00"))

    def test_cuentas_pendientes_impiden_confirmacion_y_se_exponen_en_consulta(self):
        Cuenta.objects.create(
            mesa=Mesa.objects.create(numero=227),
            mozo_responsable=self.mozo,
        )

        consulta = self.client.get(self.url, {"mozo_id": self.mozo.pk})
        response = self.client.post(
            self.url,
            self.payload(),
            format="json",
        )

        self.assertEqual(consulta.status_code, status.HTTP_200_OK)
        self.assertTrue(consulta.data["mozo"]["tiene_cuentas_pendientes"])
        self.assertEqual(consulta.data["mozo"]["cuentas_pendientes"], 1)
        self.assertEqual(consulta.data["mozo"]["estado_cierre"], "BLOQUEADO")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(CierreRecaudacionMozo.objects.exists())

    def test_sin_turno_abierto_no_consulta_ni_confirma(self):
        self.turno.estado = Turno.Estado.CERRADO
        self.turno.fecha_cierre = timezone.now()
        self.turno.cerrado_por = self.barra_user
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])

        consulta = self.client.get(self.url, {"mozo_id": self.mozo.pk})
        confirmacion = self.client.post(
            self.url,
            self.payload(),
            format="json",
        )

        self.assertEqual(consulta.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(confirmacion.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(CierreRecaudacionMozo.objects.exists())

    def test_reintento_idempotente_devuelve_el_cierre_original(self):
        datos = self.payload()

        primera = self.client.post(self.url, datos, format="json")
        segunda = self.client.post(self.url, datos, format="json")

        self.assertEqual(primera.status_code, status.HTTP_200_OK)
        self.assertEqual(segunda.status_code, status.HTTP_200_OK)
        self.assertEqual(segunda.data, primera.data)
        self.assertEqual(CierreRecaudacionMozo.objects.count(), 1)
        self.assertEqual(
            ImporteCierreRecaudacionMozo.objects.filter(
                cierre__clave_idempotencia=datos["clave_idempotencia"]
            ).count(),
            3,
        )

    def test_datos_invalidos_devuelven_400(self):
        casos = [
            {
                "importes_declarados": {
                    "EFECTIVO": "1.00",
                    "TRANSFERENCIA": "0.00",
                    "TARJETA": "0.00",
                    "OTRO": "0.00",
                }
            },
            {
                "importes_declarados": {
                    "EFECTIVO": "-0.01",
                    "TRANSFERENCIA": "0.00",
                    "TARJETA": "0.00",
                }
            },
            {
                "importes_declarados": {
                    "EFECTIVO": "0.001",
                    "TRANSFERENCIA": "0.00",
                    "TARJETA": "0.00",
                }
            },
            {"clave_idempotencia": "invalida"},
            {"importes_declarados": {"EFECTIVO": None}},
            {"importes_declarados": {"EFECTIVO": "abc"}},
            {"importes_declarados": None},
            {"mozo_id": self.barra_user.pk},
            {"total_esperado": "10.00"},
        ]
        for cambios in casos:
            with self.subTest(cambios=cambios):
                response = self.client.post(
                    self.url,
                    self.payload(**cambios),
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(CierreRecaudacionMozo.objects.exists())

    def test_medios_omitidos_o_vacios_se_guardan_en_cero_e_idempotencia(self):
        self.crear_cobro_servicio(
            228, self.mozo, self.turno,
            {"EFECTIVO": Decimal("12.00"), "TARJETA": Decimal("3.00")},
        )
        datos = self.payload(importes_declarados={"EFECTIVO": "10.00", "TARJETA": ""})
        respuesta = self.client.post(self.url, datos, format="json")
        self.assertEqual(respuesta.status_code, 200)
        importes = {item.medio: item for item in ImporteCierreRecaudacionMozo.objects.filter(
            cierre__clave_idempotencia=datos["clave_idempotencia"]
        )}
        self.assertEqual(set(importes), set(CobroCuenta.Medio.values))
        self.assertEqual(importes["EFECTIVO"].importe_declarado, Decimal("10.00"))
        self.assertEqual(importes["EFECTIVO"].diferencia, Decimal("-2.00"))
        self.assertEqual(importes["TRANSFERENCIA"].importe_declarado, Decimal("0.00"))
        self.assertEqual(importes["TARJETA"].importe_declarado, Decimal("0.00"))
        self.assertEqual(importes["TARJETA"].diferencia, Decimal("-3.00"))
        repetida = self.client.post(self.url, {
            **datos, "importes_declarados": {
                "EFECTIVO": "10.00", "TRANSFERENCIA": "0", "TARJETA": "0",
            },
        }, format="json")
        self.assertEqual(repetida.status_code, 200)
        self.assertEqual(repetida.data["mozo"]["cierre_id"], respuesta.data["mozo"]["cierre_id"])
        distinta = self.client.post(self.url, {
            **datos, "importes_declarados": {"EFECTIVO": "11.00"},
        }, format="json")
        self.assertEqual(distinta.status_code, 409)
        importes["EFECTIVO"].refresh_from_db()
        self.assertEqual(importes["EFECTIVO"].importe_declarado, Decimal("10.00"))

    def test_cierre_con_medios_individuales_combinados_o_omitidos(self):
        casos = [
            {"EFECTIVO": "5.00"}, {"TRANSFERENCIA": "5.00"}, {"TARJETA": "5.00"},
            {"EFECTIVO": "2.00", "TRANSFERENCIA": "3.00"}, {},
        ]
        for indice, importes in enumerate(casos):
            with self.subTest(importes=importes):
                mozo = User.objects.create_user(
                    username=f"cierre_ceros_{indice}", password="x",
                    rol=User.Rol.MOZO, sector=self.mozo.sector,
                )
                self.crear_cobro_servicio(230 + indice, mozo, self.turno, {
                    "EFECTIVO": Decimal("10.00"),
                })
                datos = self.payload(mozo_id=mozo.pk, importes_declarados=importes)
                if indice == len(casos) - 1:
                    datos.pop("importes_declarados")
                respuesta = self.client.post(self.url, datos, format="json")
                self.assertEqual(respuesta.status_code, 200)
                filas = ImporteCierreRecaudacionMozo.objects.filter(
                    cierre__clave_idempotencia=datos["clave_idempotencia"]
                )
                self.assertEqual(filas.count(), 3)
                self.assertEqual(
                    {fila.medio: fila.importe_declarado for fila in filas},
                    {medio: Decimal(importes.get(medio, "0")) for medio in CobroCuenta.Medio.values},
                )
                self.assertEqual(
                    Decimal(respuesta.data["mozo"]["total_diferencia"]),
                    sum((Decimal(valor) for valor in importes.values()), Decimal("0")) - Decimal("10"),
                )

    def test_solo_barra_del_sector_barra_puede_consultar_y_confirmar(self):
        for usuario in [
            self.mozo,
            self.cocina,
            self.administrador,
            self.barra_sector_incorrecto,
        ]:
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(user=usuario)
                consulta = self.client.get(self.url, {"mozo_id": self.mozo.pk})
                confirmacion = self.client.post(
                    self.url,
                    self.payload(),
                    format="json",
                )
                self.assertEqual(consulta.status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(
                    confirmacion.status_code,
                    status.HTTP_403_FORBIDDEN,
                )
        self.client.force_authenticate(user=None)
        consulta = self.client.get(self.url, {"mozo_id": self.mozo.pk})
        confirmacion = self.client.post(
            self.url,
            self.payload(),
            format="json",
        )
        self.assertIn(
            consulta.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )
        self.assertIn(
            confirmacion.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )
        self.assertFalse(CierreRecaudacionMozo.objects.exists())

    def test_post_con_sesion_requiere_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(
            client.login(
                username=self.barra_user.username,
                password="clave-de-prueba",
            )
        )

        response = client.post(self.url, self.payload(), format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(CierreRecaudacionMozo.objects.exists())
