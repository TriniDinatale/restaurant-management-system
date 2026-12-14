from threading import Barrier, Event, Thread, current_thread
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import skipUnlessDBFeature
from django.urls import reverse
from rest_framework.test import APIClient

from .models import Cuenta, Mesa, Pedido, PreparacionPedidoSector, SolicitudCancelacionDetalle
from .tests import TransactionTestCase
from .tests_delivery import DeliveryFixtures
from .tickets import (
    TicketConflict, consultar_tickets, imprimir_siguiente_ticket,
    registrar_resultado_ticket, reservar_siguiente_ticket,
)


class TicketTests(DeliveryFixtures, TransactionTestCase):
    client_class = APIClient

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.operador)

    def crear_salon(self, numero, productos):
        self.client.force_authenticate(user=self.mozo)
        respuesta = self.client.post(reverse("pedido-mesa-create"), {
            "mesa": Mesa.objects.create(numero=numero).pk,
            "detalles": [{"producto": producto.pk, "cantidad": cantidad}
                         for producto, cantidad in productos],
        }, format="json")
        self.client.force_authenticate(user=self.operador)
        self.assertEqual(respuesta.status_code, 201)
        return respuesta.data["id"]

    def test_comandas_globales_agrupadas_y_pedidos_independientes(self):
        salon = self.crear_salon(410, [(self.productos[1], 2), (self.productos[0], 1)])
        delivery_datos = self.datos([self.productos[2]])
        delivery = self.crear(delivery_datos)
        repetido = self.crear(delivery_datos)
        combinado = self.crear_salon(411, [
            (self.productos[1], 1), (self.productos[2], 2), (self.productos[0], 1),
        ])
        barra = self.crear(self.datos([self.productos[0]])).data["id"]
        adicional = self.client.post(
            reverse("delivery-pedido-create", kwargs={"pk": delivery.data["cuenta"]}),
            self.datos([self.productos[1]]), format="json",
        )
        self.assertEqual((delivery.status_code, repetido.status_code, adicional.status_code), (201, 200, 201))
        self.assertEqual(delivery.data["id"], repetido.data["id"])
        lista = self.client.get(reverse("ticket-list"))
        self.assertEqual(lista.status_code, 200)
        tickets = lista.data
        self.assertEqual([item["contenido"]["pedido"] for item in tickets], [
            salon, delivery.data["id"], combinado, adicional.data["id"],
        ])
        self.assertEqual(tickets[0]["contenido"]["origen"], "SALON")
        self.assertIn("410", tickets[0]["contenido"]["identificacion"])
        self.assertEqual(tickets[1]["contenido"]["origen"], "DELIVERY")
        self.assertEqual(tickets[1]["contenido"]["cuenta"], delivery.data["cuenta"])
        self.assertEqual(
            [[sector["sector"] for sector in item["contenido"]["sectores"]] for item in tickets],
            [["PIZZA"], ["PLATOS"], ["PIZZA", "PLATOS"], ["PIZZA"]],
        )
        self.assertEqual(tickets[0]["contenido"]["sectores"][0]["productos"][0]["cantidad"], 2)
        self.assertEqual(tickets[2]["contenido"]["sectores"][1]["productos"][0]["cantidad"], 2)
        enviados = []
        for _ in tickets:
            resultado = imprimir_siguiente_ticket(
                lambda contenido, intento: enviados.append(contenido["pedido"]) or True,
            )
            self.assertEqual(resultado["estado"], PreparacionPedidoSector.EstadoTicket.IMPRESO)
        self.assertEqual(enviados, [salon, delivery.data["id"], combinado, adicional.data["id"]])
        self.assertIsNone(imprimir_siguiente_ticket(lambda *_: self.fail("No debe despachar")))
        preparaciones = Pedido.objects.get(pk=combinado).preparaciones_sectoriales
        self.assertEqual(set(preparaciones.values_list("sector__nombre", flat=True)), {"PIZZA", "PLATOS", "BARRA"})
        self.assertEqual(
            set(preparaciones.filter(sector__nombre__in=["PIZZA", "PLATOS"]).values_list("estado_ticket", flat=True)),
            {"IMPRESO"},
        )
        self.assertEqual(set(preparaciones.values_list("estado", flat=True)), {"PENDIENTE"})
        self.assertEqual(
            Pedido.objects.get(pk=barra).preparaciones_sectoriales.get().estado_ticket, "PENDIENTE",
        )
        self.assertEqual(self.client.get(reverse("ticket-list"), {"sector": "BARRA"}).status_code, 400)

    def test_error_bloquea_toda_la_cocina_y_revision_actualiza_ambos_sectores(self):
        primero = self.crear(self.datos([self.productos[1], self.productos[2]])).data["id"]
        segundo = self.crear(self.datos([self.productos[2]])).data["id"]
        resultado = imprimir_siguiente_ticket(lambda *_: False)
        ticket = resultado["contenido"]["ticket"]
        preparaciones = Pedido.objects.get(pk=primero).preparaciones_sectoriales
        self.assertEqual(set(preparaciones.values_list("estado_ticket", flat=True)), {"INCIERTO"})
        with self.assertRaises(TicketConflict):
            imprimir_siguiente_ticket(lambda *_: self.fail("No debe despachar"))
        url = reverse("ticket-revision", kwargs={"pk": ticket})
        self.assertEqual(self.client.post(url, {
            "accion": "REINTENTAR", "observaciones": "",
        }, format="json").status_code, 400)
        revision = self.client.post(url, {
            "accion": "REINTENTAR", "observaciones": "Impresora detenida; sin papel impreso.",
        }, format="json")
        self.assertEqual(revision.status_code, 200)
        self.assertEqual(revision.data["revisado_por"], self.operador.pk)
        self.assertEqual(set(preparaciones.values_list("estado_ticket", flat=True)), {"PENDIENTE"})
        nuevo = imprimir_siguiente_ticket(lambda *_: True)
        self.assertEqual(nuevo["contenido"]["pedido"], primero)
        self.assertNotEqual(nuevo["intento"], resultado["intento"])
        self.assertEqual(imprimir_siguiente_ticket(lambda *_: True)["contenido"]["pedido"], segundo)

    def test_excepcion_y_proceso_interrumpido_no_se_marcan_impresos(self):
        pedido = self.crear(self.datos([self.productos[1], self.productos[2]])).data["id"]

        def error(*_):
            raise OSError("Impresora desconectada")

        with self.assertRaisesRegex(OSError, "desconectada"):
            imprimir_siguiente_ticket(error)
        preparaciones = Pedido.objects.get(pk=pedido).preparaciones_sectoriales
        self.assertEqual(set(preparaciones.values_list("estado_ticket", flat=True)), {"INCIERTO"})
        ticket = preparaciones.order_by("pk").first().pk
        self.client.post(reverse("ticket-revision", kwargs={"pk": ticket}), {
            "accion": "REINTENTAR", "observaciones": "Sin impresión; envío detenido.",
        }, format="json")
        reserva = reservar_siguiente_ticket()
        with self.assertRaises(TicketConflict):
            reservar_siguiente_ticket()
        respuesta = self.client.post(reverse("ticket-revision", kwargs={"pk": ticket}), {
            "accion": "NO_REIMPRIMIR", "observaciones": "Revisado físicamente; no reimprimir.",
        }, format="json")
        self.assertEqual(respuesta.data["estado"], "OMITIDO")
        with self.assertRaises(TicketConflict):
            registrar_resultado_ticket(ticket, reserva["intento"], True)
        self.assertEqual(set(preparaciones.values_list("estado_ticket", flat=True)), {"OMITIDO"})

    def test_cancelacion_pendiente_bloquea_y_aceptada_ajusta_cantidad(self):
        pedido = self.crear_salon(412, [(self.productos[1], 3), (self.productos[2], 1)])
        detalle = Pedido.objects.get(pk=pedido).detalles.get(sector_destino=self.pizza)
        solicitud = SolicitudCancelacionDetalle.objects.create(
            detalle=detalle, solicitante=self.mozo, cantidad=1,
            clave_idempotencia=uuid4(), motivo="Cambio",
        )
        with self.assertRaises(TicketConflict):
            reservar_siguiente_ticket()
        solicitud.estado = SolicitudCancelacionDetalle.Estado.ACEPTADA
        solicitud.save(update_fields=["estado"])
        resultado = imprimir_siguiente_ticket(lambda *_: True)
        self.assertEqual(resultado["contenido"]["sectores"][0]["productos"][0]["cantidad"], 2)

    def test_solo_barra_puede_consultar_y_revisar(self):
        pedido = self.crear(self.datos([self.productos[1]])).data["id"]
        reserva = reservar_siguiente_ticket()
        url = reverse("ticket-revision", kwargs={"pk": reserva["contenido"]["ticket"]})
        for usuario in (self.mozo, self.cocina, self.admin):
            self.client.force_authenticate(user=usuario)
            self.assertEqual(self.client.get(reverse("ticket-list")).status_code, 403)
            self.assertEqual(self.client.post(url, {
                "accion": "NO_REIMPRIMIR", "observaciones": "Revisado",
            }, format="json").status_code, 403)
        self.assertEqual(Pedido.objects.get(pk=pedido).preparaciones_sectoriales.get().estado_ticket, "ENVIANDO")

    def test_despacho_rechaza_transaccion_externa_antes_de_enviar(self):
        pedido = self.crear(self.datos([self.productos[1]])).data["id"]
        with transaction.atomic():
            with self.assertRaises(TicketConflict):
                imprimir_siguiente_ticket(lambda *_: self.fail("No debe despachar"))
        transaction.set_autocommit(False)
        try:
            with self.assertRaises(TicketConflict):
                reservar_siguiente_ticket()
        finally:
            transaction.rollback()
            transaction.set_autocommit(True)
        preparacion = PreparacionPedidoSector.objects.get(pedido_id=pedido, sector=self.pizza)
        self.assertEqual(preparacion.estado_ticket, "PENDIENTE")
        self.assertIsNone(preparacion.ticket_intento)

    def test_estados_inconsistentes_no_permiten_despachar(self):
        pedido = self.crear(self.datos([self.productos[1], self.productos[2]])).data["id"]
        PreparacionPedidoSector.objects.filter(pedido_id=pedido, sector=self.pizza).update(
            estado_ticket="HISTORICO",
        )
        with self.assertRaises(TicketConflict):
            reservar_siguiente_ticket()
        self.assertEqual(self.client.get(reverse("ticket-list")).status_code, 409)


class TicketConcurrenciaTests(DeliveryFixtures, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_orden_global_espera_pedido_anterior_no_confirmado_de_otro_sector(self):
        mesa = Mesa.objects.create(numero=413)
        Cuenta.objects.create(mesa=mesa, mozo_responsable=self.mozo)
        asignado, liberar, esperando_bloqueos = Event(), Event(), Event()
        resultados, errores = [], []
        original = Pedido.objects.create
        from .tickets import bloquear_sectores_cocina

        def crear_pedido(*args, **kwargs):
            pedido = original(*args, **kwargs)
            if current_thread().name == "salon":
                asignado.set()
                if not liberar.wait(timeout=20):
                    raise TimeoutError("No se liberó el pedido de salón.")
            return pedido

        def bloquear():
            esperando_bloqueos.set()
            return bloquear_sectores_cocina()

        def enviar_salon():
            close_old_connections()
            try:
                cliente = APIClient()
                cliente.force_authenticate(user=self.mozo)
                response = cliente.post(reverse("pedido-mesa-create"), {
                    "mesa": mesa.pk,
                    "detalles": [{"producto": self.productos[1].pk, "cantidad": 1}],
                }, format="json")
                resultados.append(("SALON", response.status_code, response.data["id"]))
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        def despachar():
            close_old_connections()
            try:
                resultados.append(("IMPRESION", imprimir_siguiente_ticket(lambda *_: True)["contenido"]["pedido"]))
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        with patch("pedidos.serializers.Pedido.objects.create", side_effect=crear_pedido), \
                patch("pedidos.tickets.bloquear_sectores_cocina", side_effect=bloquear):
            a = Thread(target=enviar_salon, name="salon")
            a.start()
            self.assertTrue(asignado.wait(timeout=10))
            try:
                cliente = APIClient()
                cliente.force_authenticate(user=self.operador)
                delivery = cliente.post(self.url, self.datos([self.productos[2]]), format="json")
                self.assertEqual(delivery.status_code, 201)
                b = Thread(target=despachar, name="despacho")
                b.start()
                self.assertTrue(esperando_bloqueos.wait(timeout=10))
                b.join(timeout=0.3)
                self.assertTrue(b.is_alive())
            finally:
                liberar.set()
            a.join(timeout=20)
            b.join(timeout=20)
        self.assertFalse(a.is_alive() or b.is_alive())
        self.assertEqual(errores, [])
        salon_id = next(item[2] for item in resultados if item[0] == "SALON")
        self.assertEqual(next(item[1] for item in resultados if item[0] == "IMPRESION"), salon_id)
        self.assertEqual(imprimir_siguiente_ticket(lambda *_: True)["contenido"]["pedido"], delivery.data["id"])

    @skipUnlessDBFeature("has_select_for_update")
    def test_despachadores_concurrentes_no_reservan_comandas_distintas(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.operador)
        self.assertEqual(self.crear(self.datos([self.productos[1]])).status_code, 201)
        self.assertEqual(self.crear(self.datos([self.productos[2]])).status_code, 201)
        barrera = Barrier(2)
        resultados, errores = [], []

        def reservar():
            close_old_connections()
            try:
                barrera.wait(timeout=10)
                try:
                    resultados.append(reservar_siguiente_ticket())
                except TicketConflict:
                    resultados.append("bloqueado")
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [Thread(target=reservar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=20)
        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(errores, [])
        self.assertEqual(sum(item == "bloqueado" for item in resultados), 1)
        self.assertEqual(PreparacionPedidoSector.objects.filter(estado_ticket="ENVIANDO").count(), 1)


class TicketMigracionTests(TransactionTestCase):
    def test_preparaciones_anteriores_no_se_despachan(self):
        executor = MigrationExecutor(connection)
        destinos = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(destinos))
        executor.migrate([("pedidos", "0018_cuenta_tipo_pedido_clave_idempotencia_delivery_and_more")])
        apps = executor.loader.project_state([
            ("pedidos", "0018_cuenta_tipo_pedido_clave_idempotencia_delivery_and_more"),
            ("usuarios", "0004_alter_user_options_user_es_delivery_and_more"),
        ]).apps
        sector = apps.get_model("usuarios", "Sector").objects.create(nombre="PIZZA")
        mozo = apps.get_model("usuarios", "User").objects.create(username="mozo_historico", rol="MOZO")
        mesa = apps.get_model("pedidos", "Mesa").objects.create(numero=414, zona="SALON")
        cuenta = apps.get_model("pedidos", "Cuenta").objects.create(mesa_id=mesa.pk, mozo_responsable_id=mozo.pk)
        pedido = apps.get_model("pedidos", "Pedido").objects.create(
            mesa_id=mesa.pk, cuenta_id=cuenta.pk, mozo_id=mozo.pk,
        )
        prep = apps.get_model("pedidos", "PreparacionPedidoSector").objects.create(
            pedido_id=pedido.pk, sector_id=sector.pk,
        )
        MigrationExecutor(connection).migrate(destinos)
        actual = PreparacionPedidoSector.objects.get(pk=prep.pk)
        self.assertEqual(actual.estado_ticket, "HISTORICO")
        self.assertEqual(actual.estado, "PENDIENTE")
        self.assertEqual(consultar_tickets(), [])
