from decimal import Decimal
from threading import Barrier, Event, Thread
from uuid import uuid4

from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import skipUnlessDBFeature
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from productos.models import Categoria, Producto
from usuarios.models import Sector, User

from .models import (
    AvisoCargaBarra, AvisoRetiro, CobroCuenta, Cuenta, Mesa, Pedido, Turno,
)
from .services import (
    CierreRecaudacionConflict, confirmar_cierre_general,
    confirmar_cierre_recaudacion_mozo, resumen_cierre_general,
)
from .tests import TransactionTestCase


class DeliveryFixtures:
    def setUp(self):
        super().setUp()
        self.salon = Sector.objects.create(nombre=Sector.Nombre.SALON)
        self.barra = Sector.objects.create(nombre=Sector.Nombre.BARRA)
        self.pizza = Sector.objects.create(nombre=Sector.Nombre.PIZZA)
        self.platos = Sector.objects.create(nombre=Sector.Nombre.PLATOS)
        self.tecnico = User.objects.create_user(
            username="delivery", password=None, rol=User.Rol.MOZO,
            sector=self.salon, is_active=False, es_delivery=True,
        )
        self.operador = User.objects.create_user(
            username="operador", password="test-password", rol=User.Rol.BARRA,
            sector=self.barra,
        )
        self.mozo = User.objects.create_user(
            username="mozo_delivery_test", password="test-password", rol=User.Rol.MOZO,
            sector=self.salon,
        )
        self.cocina = User.objects.create_user(
            username="cocina_delivery_test", password="test-password", rol=User.Rol.COCINA,
            sector=self.pizza,
        )
        self.admin = User.objects.create_user(
            username="admin_delivery_test", password="test-password",
            rol=User.Rol.ADMINISTRADOR,
        )
        self.turno = Turno.objects.create(
            tipo_turno=Turno.Tipo.TURNO_1, abierto_por=self.operador,
            importe_inicial_caja=Decimal("0"), clave_idempotencia=uuid4(),
        )
        categoria = Categoria.objects.create(nombre="Delivery test")
        self.productos = [
            Producto.objects.create(
                nombre=f"Producto {sector.nombre}", categoria=categoria,
                precio=Decimal("10.00"), sector_destino=sector,
            )
            for sector in (self.barra, self.pizza, self.platos)
        ]
        self.url = reverse("delivery-cuentas")

    def datos(self, productos=None, clave=None):
        return {
            "clave_idempotencia": str(clave or uuid4()),
            "detalles": [
                {"producto": producto.pk, "cantidad": 1}
                for producto in (productos if productos is not None else self.productos)
            ],
        }

    def crear(self, datos=None):
        return self.client.post(self.url, datos or self.datos(), format="json")

    def habilitar_retiro(self, pedido_id):
        pedido = Pedido.objects.get(pk=pedido_id)
        preparacion = pedido.preparaciones_sectoriales.filter(sector=self.barra).first()
        if preparacion:
            response = self.client.patch(
                reverse("detalle-preparacion-estado", kwargs={"pk": preparacion.pk}),
                {"estado": "LISTO"}, format="json",
            )
            self.assertEqual(response.status_code, 200)
        if pedido.preparaciones_sectoriales.filter(sector__in=[self.pizza, self.platos]).exists():
            response = self.client.post(reverse("barra-retiro-confirmar", kwargs={"pk": pedido_id}))
            self.assertEqual(response.status_code, 200)


class DeliveryAPITests(DeliveryFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.operador)

    def test_cuentas_independientes_agregados_y_preparaciones(self):
        primera = self.crear()
        segunda = self.crear(self.datos([self.productos[0]]))
        self.assertEqual(primera.status_code, 201)
        self.assertEqual(segunda.status_code, 201)
        self.assertNotEqual(primera.data["cuenta"], segunda.data["cuenta"])
        cuenta = Cuenta.objects.get(pk=primera.data["cuenta"])
        pedido = Pedido.objects.get(pk=primera.data["id"])
        self.assertEqual(cuenta.tipo, Cuenta.Tipo.DELIVERY)
        self.assertIsNone(cuenta.mesa_id)
        self.assertEqual(cuenta.mozo_responsable, self.tecnico)
        self.assertIsNone(pedido.mesa_id)
        self.assertEqual(pedido.mozo, self.tecnico)
        self.assertEqual(pedido.creado_por, self.operador)
        self.assertEqual(
            set(pedido.preparaciones_sectoriales.values_list("sector__nombre", flat=True)),
            {"BARRA", "PIZZA", "PLATOS"},
        )
        self.assertFalse(AvisoCargaBarra.objects.filter(pedido=pedido).exists())
        url_agregar = reverse("delivery-pedido-create", kwargs={"pk": cuenta.pk})
        agregado = self.client.post(url_agregar, self.datos([self.productos[1]]), format="json")
        self.assertEqual(agregado.status_code, 201)
        self.assertEqual(agregado.data["cuenta"], cuenta.pk)
        detalle = self.client.get(reverse("delivery-cuenta-detalle", kwargs={"pk": cuenta.pk}))
        otro = self.client.get(reverse("delivery-cuenta-detalle", kwargs={"pk": segunda.data["cuenta"]}))
        self.assertEqual(detalle.status_code, 200)
        self.assertEqual(detalle.data["identificacion"], f"Delivery #{cuenta.pk}")
        self.assertEqual(len(detalle.data["pedidos"]), 2)
        self.assertTrue(detalle.data["pedidos"][0]["agregado_por_barra"])
        self.assertEqual(detalle.data["pedidos"][0]["autor_id"], self.operador.pk)
        self.assertEqual(detalle.data["total"], "40.00")
        self.assertEqual(len(otro.data["pedidos"]), 1)
        self.assertEqual(otro.data["total"], "10.00")
        self.assertEqual(len(self.client.get(self.url).data), 2)
        self.assertEqual(self.client.get(reverse("cuenta-create")).data, [])

    def test_idempotencia_y_conflictos_de_datos_ruta_y_operador(self):
        datos = self.datos()
        primera = self.crear(datos)
        repetida = self.crear(datos)
        self.assertEqual((primera.status_code, repetida.status_code), (201, 200))
        self.assertEqual(primera.data, repetida.data)
        alterados = {**datos, "detalles": [{"producto": self.productos[0].pk, "cantidad": 2}]}
        self.assertEqual(self.crear(alterados).status_code, 409)
        url_agregar = reverse("delivery-pedido-create", kwargs={"pk": primera.data["cuenta"]})
        self.assertEqual(self.client.post(url_agregar, datos, format="json").status_code, 409)
        otros = self.datos([self.productos[0]])
        agregado = self.client.post(url_agregar, otros, format="json")
        reintento = self.client.post(url_agregar, otros, format="json")
        self.assertEqual((agregado.status_code, reintento.status_code), (201, 200))
        self.assertEqual(agregado.data, reintento.data)
        otro_operador = User.objects.create_user(
            username="otra_barra_delivery", password="test-password",
            rol=User.Rol.BARRA, sector=self.barra,
        )
        self.client.force_authenticate(user=otro_operador)
        self.assertEqual(self.crear(datos).status_code, 409)
        self.assertEqual(Cuenta.objects.count(), 1)
        self.assertEqual(Pedido.objects.count(), 2)

    def test_permisos_campos_no_autorizados_y_aislamiento_salon(self):
        datos = self.datos()
        for campo in ("mozo", "mozo_responsable", "mesa", "tipo"):
            with self.subTest(campo=campo):
                self.assertEqual(self.crear({**datos, campo: self.mozo.pk}).status_code, 400)
        detalle_extra = self.datos()
        detalle_extra["detalles"][0]["precio_unitario"] = "0.01"
        self.assertEqual(self.crear(detalle_extra).status_code, 400)
        cuenta_salon = Cuenta.objects.create(
            mesa=Mesa.objects.create(numero=5), mozo_responsable=self.mozo,
        )
        url_agregar = reverse("delivery-pedido-create", kwargs={"pk": cuenta_salon.pk})
        self.assertEqual(self.client.post(url_agregar, datos, format="json").status_code, 404)
        for usuario in (self.mozo, self.cocina, self.admin):
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)
                self.assertEqual(self.client.post(self.url, datos, format="json").status_code, 403)
                self.assertEqual(self.client.get(self.url).status_code, 403)
                self.assertEqual(self.client.post(url_agregar, datos, format="json").status_code, 403)
        self.assertFalse(Pedido.objects.exists())

    def test_delivery_no_es_accesible_por_endpoints_de_salon(self):
        pedido = self.crear()
        cuenta_id = pedido.data["cuenta"]
        self.assertEqual(self.client.get(reverse("cuenta-consumo", kwargs={"pk": cuenta_id})).status_code, 404)
        self.client.force_authenticate(user=self.mozo)
        self.assertEqual(self.client.get(reverse("cuenta-consumo", kwargs={"pk": cuenta_id})).status_code, 404)
        self.assertEqual(self.client.get(reverse("delivery-cuenta-detalle", kwargs={"pk": cuenta_id})).status_code, 403)

    def test_producto_inactivo_o_detalles_invalidos_no_crean_cuenta(self):
        self.productos[0].activo = False
        self.productos[0].save(update_fields=["activo"])
        self.assertEqual(self.crear(self.datos([self.productos[0]])).status_code, 400)
        self.assertEqual(self.crear(self.datos([])).status_code, 400)
        self.assertFalse(Cuenta.objects.exists())

    def test_usuario_tecnico_no_puede_iniciar_sesion_y_requiere_configuracion_segura(self):
        self.tecnico.set_password("test-password")
        self.tecnico.save(update_fields=["password"])
        self.assertFalse(APIClient().login(username="delivery", password="test-password"))
        self.assertEqual(self.crear().status_code, 503)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=self.tecnico.pk).update(is_active=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                username="otro_tecnico", password=None, rol=User.Rol.MOZO,
                sector=self.salon, is_active=False, es_delivery=True,
            )
        self.assertFalse(Cuenta.objects.exists())

    def test_usuario_tecnico_ausente_rechaza_operacion(self):
        self.tecnico.delete()
        self.assertEqual(self.crear().status_code, 503)
        self.assertFalse(Cuenta.objects.exists())

    def test_turno_y_cierre_tecnico_bloquean_nuevos_pedidos(self):
        self.turno.estado = Turno.Estado.CERRADO
        self.turno.fecha_cierre = self.turno.fecha_apertura
        self.turno.cerrado_por = self.operador
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])
        self.assertEqual(self.crear().status_code, 409)
        self.turno.estado = Turno.Estado.ABIERTO
        self.turno.fecha_cierre = None
        self.turno.cerrado_por = None
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])
        confirmar_cierre_recaudacion_mozo(
            mozo=self.tecnico, confirmado_por=self.operador, clave_idempotencia=uuid4(),
            importes_declarados={medio: "0" for medio in ("EFECTIVO", "TRANSFERENCIA", "TARJETA")},
        )
        self.assertEqual(self.crear().status_code, 409)
        self.assertFalse(Cuenta.objects.exists())
        cuenta = Cuenta.objects.create(tipo=Cuenta.Tipo.DELIVERY, mozo_responsable=self.tecnico)
        url_agregar = reverse("delivery-pedido-create", kwargs={"pk": cuenta.pk})
        self.assertEqual(self.client.post(url_agregar, self.datos(), format="json").status_code, 409)
        self.assertFalse(Pedido.objects.exists())

    def test_cierre_general_detecta_cuenta_delivery_pendiente(self):
        respuesta = self.crear()
        resumen = resumen_cierre_general(self.turno)
        self.assertEqual(resumen["cuentas_pendientes"][0]["mesa"], respuesta.data["identificacion"])
        with self.assertRaises(CierreRecaudacionConflict):
            confirmar_cierre_general(
                turno_id=self.turno.pk, confirmado_por=self.operador, revision=resumen["revision"],
            )
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.ABIERTO)

    def test_fila_compartida_y_recepcion_sin_aviso_a_mozo(self):
        self.client.force_authenticate(user=self.mozo)
        salon = self.client.post(reverse("pedido-mesa-create"), {
            "mesa": Mesa.objects.create(numero=8).pk,
            "detalles": [{"producto": self.productos[1].pk, "cantidad": 1}],
        }, format="json")
        self.assertEqual(salon.status_code, 201)
        self.client.force_authenticate(user=self.operador)
        delivery = self.crear(self.datos([self.productos[1]]))
        self.client.force_authenticate(user=self.cocina)
        fila = self.client.get(reverse("detalle-preparacion-list"))
        self.assertEqual(fila.status_code, 200)
        self.assertEqual([item["pedido"] for item in fila.data], [salon.data["id"], delivery.data["id"]])
        self.assertEqual(fila.data[1]["identificacion"], delivery.data["identificacion"])
        self.client.force_authenticate(user=self.operador)
        pendientes = self.client.get(reverse("barra-retiros-list"))
        self.assertEqual(pendientes.status_code, 200)
        self.assertIn(delivery.data["id"], [item["pedido"] for item in pendientes.data])
        recepcion = self.client.post(reverse("barra-retiro-confirmar", kwargs={"pk": delivery.data["id"]}))
        self.assertEqual(recepcion.status_code, 200)
        aviso = AvisoRetiro.objects.get(pedido_id=delivery.data["id"], origen=AvisoRetiro.Origen.COCINA)
        self.assertIsNone(aviso.destinatario)
        self.assertEqual(aviso.generado_por, self.operador)


class DeliveryConcurrenciaTests(DeliveryFixtures, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_solicitudes_simultaneas_misma_clave_crean_una_cuenta(self):
        barrier = Barrier(2)
        resultados, errores = [], []
        datos = self.datos()

        def enviar():
            close_old_connections()
            try:
                cliente = APIClient()
                cliente.force_authenticate(user=self.operador)
                barrier.wait(timeout=10)
                response = cliente.post(self.url, datos, format="json")
                resultados.append((response.status_code, response.data["id"]))
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [Thread(target=enviar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=20)
        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(errores, [])
        self.assertEqual(sorted(status for status, _ in resultados), [200, 201])
        self.assertEqual(len({pk for _, pk in resultados}), 1)
        self.assertEqual(Cuenta.objects.count(), 1)
        self.assertEqual(Pedido.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_creacion_y_cierre_general_compiten_sin_perder_cuenta(self):
        bloqueado, liberar, cierre_iniciado = Event(), Event(), Event()
        errores, resultados = [], []
        datos = self.datos()
        revision = resumen_cierre_general(self.turno)["revision"]

        def crear():
            close_old_connections()
            try:
                with transaction.atomic():
                    Turno.objects.select_for_update().get(pk=self.turno.pk)
                    bloqueado.set()
                    if not liberar.wait(timeout=10):
                        raise TimeoutError("No se liberó el turno.")
                    cliente = APIClient()
                    cliente.force_authenticate(user=self.operador)
                    resultados.append(cliente.post(self.url, datos, format="json").status_code)
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        def cerrar():
            close_old_connections()
            try:
                cierre_iniciado.set()
                confirmar_cierre_general(
                    turno_id=self.turno.pk, confirmado_por=self.operador, revision=revision,
                )
                resultados.append("cerrado")
            except CierreRecaudacionConflict:
                resultados.append("pendiente")
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        creador, cierre = Thread(target=crear), Thread(target=cerrar)
        creador.start()
        try:
            self.assertTrue(bloqueado.wait(timeout=5))
            cierre.start()
            self.assertTrue(cierre_iniciado.wait(timeout=5))
        finally:
            liberar.set()
            creador.join(timeout=20)
            if cierre.ident is not None:
                cierre.join(timeout=20)
        self.assertFalse(creador.is_alive())
        self.assertFalse(cierre.is_alive())
        self.assertEqual(errores, [])
        self.assertCountEqual(resultados, [201, "pendiente"])
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, Turno.Estado.ABIERTO)

    @skipUnlessDBFeature("has_select_for_update")
    def test_creacion_y_cierre_tecnico_compiten_sin_omitir_cuenta(self):
        bloqueado, liberar, cierre_iniciado = Event(), Event(), Event()
        errores, resultados = [], []

        def crear():
            close_old_connections()
            try:
                with transaction.atomic():
                    Turno.objects.select_for_update().get(pk=self.turno.pk)
                    bloqueado.set()
                    if not liberar.wait(timeout=10):
                        raise TimeoutError("No se liberó el turno.")
                    cliente = APIClient()
                    cliente.force_authenticate(user=self.operador)
                    resultados.append(cliente.post(self.url, self.datos(), format="json").status_code)
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        def cerrar():
            close_old_connections()
            try:
                cierre_iniciado.set()
                confirmar_cierre_recaudacion_mozo(
                    mozo=self.tecnico, confirmado_por=self.operador,
                    clave_idempotencia=uuid4(),
                    importes_declarados={medio: "0" for medio in ("EFECTIVO", "TRANSFERENCIA", "TARJETA")},
                )
                resultados.append("cerrado")
            except CierreRecaudacionConflict:
                resultados.append("pendiente")
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        creador, cierre = Thread(target=crear), Thread(target=cerrar)
        creador.start()
        try:
            self.assertTrue(bloqueado.wait(timeout=5))
            cierre.start()
            self.assertTrue(cierre_iniciado.wait(timeout=5))
        finally:
            liberar.set()
            creador.join(timeout=20)
            if cierre.ident is not None:
                cierre.join(timeout=20)
        self.assertFalse(creador.is_alive())
        self.assertFalse(cierre.is_alive())
        self.assertEqual(errores, [])
        self.assertCountEqual(resultados, [201, "pendiente"])
        self.assertFalse(self.tecnico.cierres_recaudacion.exists())


class CobroDeliveryAPITests(DeliveryFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.operador)

    def crear_cuenta_lista(self, productos=None):
        respuesta = self.crear(self.datos(productos))
        self.assertEqual(respuesta.status_code, 201)
        self.habilitar_retiro(respuesta.data["id"])
        return respuesta.data["cuenta"]

    def cobrar(self, cuenta_id, importes, total="30.00", clave=None):
        return self.client.post(
            reverse("delivery-cuenta-cobrar", kwargs={"pk": cuenta_id}),
            {
                "clave_idempotencia": str(clave or uuid4()),
                "total_esperado": total,
                "importes": importes,
            },
            format="json",
        )

    def test_cobro_individual_por_cada_medio_cierra_cuenta(self):
        for medio in ("EFECTIVO", "TRANSFERENCIA", "TARJETA"):
            with self.subTest(medio=medio):
                cuenta_id = self.crear_cuenta_lista()
                response = self.cobrar(cuenta_id, [{"medio": medio, "importe": "30.00"}])
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.data["mozo"], self.tecnico.pk)
                cobro = CobroCuenta.objects.get(cuenta_id=cuenta_id)
                self.assertEqual(cobro.turno_id, self.turno.pk)
                self.assertEqual(cobro.mozo_id, self.tecnico.pk)
                self.assertEqual(cobro.total_cobrado, Decimal("30.00"))
                self.assertEqual(list(cobro.importes.values_list("medio", "importe")), [
                    (medio, Decimal("30.00")),
                ])
                cuenta = Cuenta.objects.get(pk=cuenta_id)
                self.assertEqual(cuenta.estado, Cuenta.Estado.CERRADA)
                self.assertIsNotNone(cuenta.fecha_cierre)
                self.assertEqual(
                    self.client.post(
                        reverse("delivery-pedido-create", kwargs={"pk": cuenta_id}),
                        self.datos(), format="json",
                    ).status_code,
                    404,
                )

    def test_pago_dividido_idempotencia_y_conflictos(self):
        cuenta_id = self.crear_cuenta_lista()
        importes = [
            {"medio": "EFECTIVO", "importe": "10.00"},
            {"medio": "TRANSFERENCIA", "importe": "5.00"},
            {"medio": "TARJETA", "importe": "15.00"},
        ]
        clave = uuid4()
        primero = self.cobrar(cuenta_id, importes, clave=clave)
        repetido = self.cobrar(cuenta_id, list(reversed(importes)), clave=clave)
        self.assertEqual((primero.status_code, repetido.status_code), (201, 200))
        self.assertEqual(primero.data["id"], repetido.data["id"])
        self.assertEqual(self.cobrar(cuenta_id, importes, total="29.00", clave=clave).status_code, 409)
        self.assertEqual(self.cobrar(cuenta_id, importes).status_code, 404)
        otra = self.crear_cuenta_lista()
        self.assertEqual(self.cobrar(otra, importes, clave=clave).status_code, 409)
        self.assertEqual(CobroCuenta.objects.count(), 1)

    def test_rechaza_pagos_invalidos_y_preparaciones_pendientes(self):
        pendiente = self.crear()
        cuenta_id = pendiente.data["cuenta"]
        efectivo = [{"medio": "EFECTIVO", "importe": "30.00"}]
        self.assertEqual(self.cobrar(cuenta_id, efectivo).status_code, 409)
        self.habilitar_retiro(pendiente.data["id"])
        self.assertEqual(self.cobrar(cuenta_id, efectivo, total="29.00").status_code, 409)
        self.assertEqual(self.cobrar(cuenta_id, [{"medio": "EFECTIVO", "importe": "29.00"}]).status_code, 400)
        self.assertEqual(self.cobrar(cuenta_id, [
            {"medio": "EFECTIVO", "importe": "15.00"},
            {"medio": "EFECTIVO", "importe": "15.00"},
        ]).status_code, 400)
        self.assertFalse(CobroCuenta.objects.exists())
        self.assertEqual(Cuenta.objects.get(pk=cuenta_id).estado, Cuenta.Estado.ABIERTA)

    def test_permisos_no_habilitan_cobro_de_salon(self):
        cuenta_id = self.crear_cuenta_lista()
        datos = [{"medio": "EFECTIVO", "importe": "30.00"}]
        cuenta_salon = Cuenta.objects.create(
            mesa=Mesa.objects.create(numero=405), mozo_responsable=self.mozo,
        )
        self.assertEqual(self.cobrar(cuenta_salon.pk, datos).status_code, 404)
        self.assertEqual(
            self.client.post(reverse("cuenta-cobrar", kwargs={"pk": cuenta_salon.pk}), {}, format="json").status_code,
            403,
        )
        for usuario in (self.mozo, self.cocina, self.admin):
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(user=usuario)
                self.assertEqual(self.cobrar(cuenta_id, datos).status_code, 403)
        self.assertFalse(CobroCuenta.objects.exists())

    def test_turno_y_cierre_tecnico_bloquean_cobro_nuevo(self):
        cuenta_id = self.crear_cuenta_lista()
        self.turno.estado = Turno.Estado.CERRADO
        self.turno.fecha_cierre = self.turno.fecha_apertura
        self.turno.cerrado_por = self.operador
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])
        importes = [{"medio": "EFECTIVO", "importe": "30.00"}]
        self.assertEqual(self.cobrar(cuenta_id, importes).status_code, 409)
        self.turno.estado = Turno.Estado.ABIERTO
        self.turno.fecha_cierre = None
        self.turno.cerrado_por = None
        self.turno.save(update_fields=["estado", "fecha_cierre", "cerrado_por"])
        cuenta = Cuenta.objects.get(pk=cuenta_id)
        cuenta.estado = Cuenta.Estado.CERRADA
        cuenta.save(update_fields=["estado"])
        # Se simula una cuenta inconsistente para verificar el guard del cierre.
        with transaction.atomic():
            from .models import CierreRecaudacionMozo, ImporteCierreRecaudacionMozo
            cierre = CierreRecaudacionMozo.objects.create(
                turno=self.turno, mozo=self.tecnico, confirmado_por=self.operador,
                clave_idempotencia=uuid4(), cantidad_cobros=0, total_esperado=0,
                total_declarado=0, total_diferencia=0,
            )
            ImporteCierreRecaudacionMozo.objects.bulk_create([
                ImporteCierreRecaudacionMozo(
                    cierre=cierre, medio=medio, importe_esperado=0,
                    importe_declarado=0, diferencia=0,
                )
                for medio in ("EFECTIVO", "TRANSFERENCIA", "TARJETA")
            ])
        cuenta.estado = Cuenta.Estado.ABIERTA
        cuenta.save(update_fields=["estado"])
        self.assertEqual(self.cobrar(cuenta_id, importes).status_code, 409)
        self.assertFalse(CobroCuenta.objects.exists())

    def test_cierre_tecnico_y_general_contabilizan_una_sola_vez(self):
        self.turno.importe_inicial_caja = Decimal("500.00")
        self.turno.save(update_fields=["importe_inicial_caja"])
        cuenta_id = self.crear_cuenta_lista()
        importes = [
            {"medio": "EFECTIVO", "importe": "10.00"},
            {"medio": "TRANSFERENCIA", "importe": "5.00"},
            {"medio": "TARJETA", "importe": "15.00"},
        ]
        self.assertEqual(self.cobrar(cuenta_id, importes).status_code, 201)
        resumen = resumen_cierre_general(self.turno)
        self.assertEqual([m["id"] for m in resumen["mozos_pendientes"]], [self.tecnico.pk])
        cierre = confirmar_cierre_recaudacion_mozo(
            mozo=self.tecnico, confirmado_por=self.operador, clave_idempotencia=uuid4(),
            importes_declarados={"EFECTIVO": "9.00", "TRANSFERENCIA": "5.00", "TARJETA": "16.00"},
        )
        self.assertEqual(cierre.cantidad_cobros, 1)
        resumen = resumen_cierre_general(self.turno)
        self.assertEqual(resumen["esperados"], {"EFECTIVO": "10.00", "TRANSFERENCIA": "5.00", "TARJETA": "15.00"})
        self.assertEqual(resumen["declarados"], {"EFECTIVO": "9.00", "TRANSFERENCIA": "5.00", "TARJETA": "16.00"})
        turno = confirmar_cierre_general(
            turno_id=self.turno.pk, confirmado_por=self.operador, revision=resumen["revision"],
        )
        self.assertEqual(turno.cierre_general["diferencias"], {
            "EFECTIVO": "-1.00", "TRANSFERENCIA": "0.00", "TARJETA": "1.00",
        })
        self.assertEqual(CobroCuenta.objects.count(), 1)

    def test_cierre_por_api_separa_delivery_de_recaudacion_de_salon(self):
        delivery = self.crear()
        cuenta_delivery = delivery.data["cuenta"]
        self.client.force_authenticate(user=self.mozo)
        salon = self.client.post(reverse("pedido-mesa-create"), {
            "mesa": Mesa.objects.create(numero=406).pk,
            "detalles": [{"producto": self.productos[0].pk, "cantidad": 1}],
        }, format="json")
        self.assertEqual(salon.status_code, 201)
        self.client.force_authenticate(user=self.operador)
        self.habilitar_retiro(delivery.data["id"])
        self.habilitar_retiro(salon.data["id"])
        recaudacion_url = reverse("turno-recaudacion-mozo")
        cierre_delivery = {
            "mozo_id": self.tecnico.pk,
            "clave_idempotencia": str(uuid4()),
            "importes_declarados": {"EFECTIVO": "30.00"},
        }
        self.assertEqual(self.client.post(recaudacion_url, cierre_delivery, format="json").status_code, 409)
        self.assertEqual(self.cobrar(cuenta_delivery, [
            {"medio": "EFECTIVO", "importe": "30.00"},
        ]).status_code, 201)
        self.client.force_authenticate(user=self.mozo)
        cuenta_salon_id = Pedido.objects.get(pk=salon.data["id"]).cuenta_id
        pago_salon = self.client.post(reverse("cuenta-cobrar", kwargs={"pk": cuenta_salon_id}), {
            "clave_idempotencia": str(uuid4()),
            "total_esperado": "10.00",
            "importes": [{"medio": "TARJETA", "importe": "10.00"}],
        }, format="json")
        self.assertEqual(pago_salon.status_code, 201)
        self.client.force_authenticate(user=self.operador)
        resumenes = self.client.get(recaudacion_url).data["mozos"]
        por_mozo = {item["mozo"]["id"]: item for item in resumenes}
        self.assertEqual(por_mozo[self.tecnico.pk]["total_esperado"], "30.00")
        self.assertEqual(por_mozo[self.mozo.pk]["total_esperado"], "10.00")
        self.assertEqual(self.client.post(recaudacion_url, cierre_delivery, format="json").status_code, 200)
        cierre_salon = self.client.post(recaudacion_url, {
            "mozo_id": self.mozo.pk, "clave_idempotencia": str(uuid4()),
            "importes_declarados": {"TARJETA": "10.00"},
        }, format="json")
        self.assertEqual(cierre_salon.status_code, 200)
        resumen = resumen_cierre_general(self.turno)
        self.assertEqual(resumen["esperados"], {
            "EFECTIVO": "30.00", "TRANSFERENCIA": "0.00", "TARJETA": "10.00",
        })
        self.assertEqual(resumen["esperados"], resumen["declarados"])
        self.assertFalse(resumen["mozos_pendientes"])
        self.assertFalse(resumen["cuentas_pendientes"])


class CobroDeliveryConcurrenciaTests(DeliveryFixtures, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_doble_cobro_simultaneo_con_misma_clave_es_idempotente(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.operador)
        pedido = self.crear()
        self.habilitar_retiro(pedido.data["id"])
        cuenta_id = pedido.data["cuenta"]
        url = reverse("delivery-cuenta-cobrar", kwargs={"pk": cuenta_id})
        datos = {
            "clave_idempotencia": str(uuid4()), "total_esperado": "30.00",
            "importes": [{"medio": "EFECTIVO", "importe": "30.00"}],
        }
        barrier = Barrier(2)
        resultados, errores = [], []

        def cobrar():
            close_old_connections()
            try:
                cliente = APIClient()
                cliente.force_authenticate(user=self.operador)
                barrier.wait(timeout=10)
                respuesta = cliente.post(url, datos, format="json")
                resultados.append((respuesta.status_code, respuesta.data["id"]))
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [Thread(target=cobrar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=20)
        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(errores, [])
        self.assertEqual(sorted(status for status, _ in resultados), [200, 201])
        self.assertEqual(len({pk for _, pk in resultados}), 1)
        self.assertEqual(CobroCuenta.objects.count(), 1)
        self.assertEqual(Cuenta.objects.get(pk=cuenta_id).estado, Cuenta.Estado.CERRADA)


class DeliveryMigracionTests(TransactionTestCase):
    def test_cuentas_existentes_se_conservan_como_salon(self):
        executor = MigrationExecutor(connection)
        destinos_originales = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(destinos_originales))
        executor.migrate([("pedidos", "0017_turno_cierre_general")])
        apps = executor.loader.project_state([("pedidos", "0017_turno_cierre_general")]).apps
        mesa = apps.get_model("pedidos", "Mesa").objects.create(numero=401, zona="SALON")
        cuenta = apps.get_model("pedidos", "Cuenta").objects.create(mesa_id=mesa.pk)
        executor = MigrationExecutor(connection)
        executor.migrate(destinos_originales)
        cuenta_actual = Cuenta.objects.get(pk=cuenta.pk)
        self.assertEqual(cuenta_actual.tipo, Cuenta.Tipo.SALON)
        self.assertEqual(cuenta_actual.mesa_id, mesa.pk)
        self.assertEqual(cuenta_actual.estado, Cuenta.Estado.ABIERTA)
