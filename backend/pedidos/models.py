
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction

from productos.models import Producto
from usuarios.models import Sector, User
from django.db.models import Q
from django.utils import timezone

class Mesa(models.Model):
    class Zona(models.TextChoices):
        SALON = "SALON", "Salón"
        VEREDA_A = "VEREDA_A", "Vereda A"
        VEREDA_B = "VEREDA_B", "Vereda B"
        CALLE_SAN_MARTIN = "CALLE_SAN_MARTIN", "Calle San Martín"

    numero = models.PositiveIntegerField()
    zona = models.CharField(
        max_length=16,
        choices=Zona.choices,
        default=Zona.SALON,
    )

    class Meta:
        ordering = ["zona", "numero"]
        constraints = [
            models.UniqueConstraint(
                fields=["zona", "numero"],
                name="unique_mesa_zona_numero",
            ),
        ]

    @property
    def identificacion(self):
        return f"{self.get_zona_display()} · Mesa {self.numero}"

    def __str__(self):
        return self.identificacion

class Cuenta(models.Model):
    class Estado(models.TextChoices):
        ABIERTA = "ABIERTA", "Abierta"
        CERRADA = "CERRADA", "Cerrada"

    class Tipo(models.TextChoices):
        SALON = "SALON", "Salón"
        DELIVERY = "DELIVERY", "Delivery"

    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.SALON)
    mesa = models.ForeignKey(
        Mesa,
        on_delete=models.PROTECT,
        related_name="cuentas",
        null=True,
        blank=True,
    )

    mozo_responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cuentas_responsable",
    )

    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.ABIERTA,
    )

    fecha_apertura = models.DateTimeField(
        auto_now_add=True,
    )

    fecha_cierre = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-fecha_apertura"]
        constraints = [
            models.UniqueConstraint(
                fields=["mesa"],
                condition=Q(estado="ABIERTA"),
                name="unique_cuenta_abierta_por_mesa",
            ),
            models.CheckConstraint(
                condition=(
                    Q(tipo="SALON", mesa__isnull=False)
                    | Q(tipo="DELIVERY", mesa__isnull=True, mozo_responsable__isnull=False)
                ),
                name="cuenta_tipo_mesa_coherente",
            ),
        ]

    @property
    def identificacion(self):
        if self.tipo == self.Tipo.DELIVERY:
            return f"Delivery #{self.pk}"
        return self.mesa.identificacion

    def __str__(self):
        return f"Cuenta {self.pk} - {self.mesa} - {self.estado}"
    
    def cerrar(self):
        if self.estado == self.Estado.CERRADA:
            raise ValidationError(
                "La cuenta ya está cerrada."
            )

        self.estado = self.Estado.CERRADA
        self.fecha_cierre = timezone.now()
        self.save(
            update_fields=["estado", "fecha_cierre"],
        )


class Turno(models.Model):
    class Tipo(models.TextChoices):
        TURNO_1 = "TURNO_1", "Turno 1 — Mañana"
        TURNO_2 = "TURNO_2", "Turno 2 — Tarde/Noche"

    class Estado(models.TextChoices):
        ABIERTO = "ABIERTO", "Abierto"
        CERRADO = "CERRADO", "Cerrado"

    tipo_turno = models.CharField(max_length=10, choices=Tipo.choices)
    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.ABIERTO,
    )
    fecha_apertura = models.DateTimeField(default=timezone.now)
    abierto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="turnos_abiertos",
    )
    importe_inicial_caja = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="turnos_cerrados",
    )
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    cierre_general = models.JSONField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-fecha_apertura", "-pk"]
        constraints = [
            # Índice sobre una constante: a lo sumo una fila ABIERTO en total.
            models.UniqueConstraint(
                models.Value(1),
                condition=Q(estado="ABIERTO"),
                name="unique_turno_abierto",
            ),
            models.CheckConstraint(
                condition=Q(importe_inicial_caja__gte=0),
                name="turno_importe_inicial_no_negativo",
            ),
            models.CheckConstraint(
                condition=Q(tipo_turno__in=["TURNO_1", "TURNO_2"]),
                name="turno_tipo_valido",
            ),
            models.CheckConstraint(
                condition=Q(estado__in=["ABIERTO", "CERRADO"]),
                name="turno_estado_valido",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        estado="ABIERTO",
                        fecha_cierre__isnull=True,
                        cerrado_por__isnull=True,
                    )
                    | Q(
                        estado="CERRADO",
                        fecha_cierre__isnull=False,
                        cerrado_por__isnull=False,
                    )
                ),
                name="turno_estado_cierre_coherente",
            ),
            models.CheckConstraint(
                condition=(
                    Q(fecha_cierre__isnull=True)
                    | Q(fecha_cierre__gte=models.F("fecha_apertura"))
                ),
                name="turno_cierre_no_anterior_apertura",
            ),
        ]

    def __str__(self):
        return f"Turno {self.pk} - {self.get_tipo_turno_display()} - {self.estado}"


class CobroCuenta(models.Model):
    class Medio(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"
        TARJETA = "TARJETA", "Tarjeta"

    cuenta = models.OneToOneField(
        Cuenta,
        on_delete=models.PROTECT,
        related_name="cobro",
    )
    mozo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cobros_cuenta",
    )
    turno = models.ForeignKey(
        Turno,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cobros",
    )
    fecha_cobro = models.DateTimeField(auto_now_add=True)
    total_cobrado = models.DecimalField(max_digits=12, decimal_places=2)
    total_esperado = models.DecimalField(max_digits=12, decimal_places=2)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(total_cobrado__gte=0),
                name="cobro_cuenta_total_no_negativo",
            ),
            models.CheckConstraint(
                condition=Q(total_esperado__gte=0),
                name="cobro_cuenta_esperado_no_negativo",
            ),
        ]


class ImportePagoCuenta(models.Model):
    cobro = models.ForeignKey(
        CobroCuenta,
        on_delete=models.PROTECT,
        related_name="importes",
    )
    medio = models.CharField(max_length=20, choices=CobroCuenta.Medio.choices)
    importe = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cobro", "medio"],
                name="unique_medio_por_cobro",
            ),
            models.CheckConstraint(
                condition=Q(importe__gt=0),
                name="importe_pago_cuenta_positivo",
            ),
        ]


class CierreRecaudacionMozo(models.Model):
    """Cierre individual y definitivo de la recaudación de un mozo en un turno.

    La creación del registro es la confirmación; no hay estados, edición ni
    anulación. Convención: diferencia = declarado - esperado (negativa =
    faltante, positiva = sobrante).

    Garantías en PostgreSQL (migración 0016, solo para estas dos tablas):
    - UPDATE, DELETE y TRUNCATE sobre cabecera e importes son rechazados;
    - al COMMIT, cada cabecera debe tener exactamente tres importes (EFECTIVO,
      TRANSFERENCIA y TARJETA, uno por medio, incluso en cero) cuyas sumas
      coincidan con los totales; por eso un cierre confirmado no admite un
      cuarto importe. Cabecera e importes se insertan en una sola transacción.
    Límites: un superusuario o el propietario de las tablas puede deshabilitar
    los triggers o eliminar las tablas; no hay inmutabilidad absoluta.
    PROTECT solo cubre el borrado de los padres.

    Reglas que NO expresa la base de datos y debe garantizar el servicio
    transaccional de confirmación:
    - el mozo tiene rol MOZO y confirmado_por es BARRA;
    - el mozo no tiene cuentas abiertas ni cuentas sin cobro, y el turno está abierto;
    - los importes esperados provienen de los cobros del turno.
    Los cobros de cuentas (CobroCuenta) no se ven afectados: admiten uno a tres
    medios, y los no usados equivalen a cero.

    Reglas del futuro cierre general del turno: se bloquea si existe cualquier
    Cuenta ABIERTA (con o sin responsable); no se trasladan cuentas entre
    turnos y el siguiente turno solo se abre tras finalizar el anterior.
    """

    turno = models.ForeignKey(
        Turno,
        on_delete=models.PROTECT,
        related_name="cierres_recaudacion",
    )
    mozo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cierres_recaudacion",
    )
    confirmado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cierres_recaudacion_confirmados",
    )
    fecha_confirmacion = models.DateTimeField(default=timezone.now)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    observaciones = models.TextField(blank=True, default="")
    cantidad_cobros = models.PositiveIntegerField()
    total_esperado = models.DecimalField(max_digits=12, decimal_places=2)
    total_declarado = models.DecimalField(max_digits=12, decimal_places=2)
    total_diferencia = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["turno_id", "mozo_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["turno", "mozo"],
                name="unique_cierre_recaudacion_por_turno_mozo",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_cobros__gte=0),
                name="cierre_recaudacion_cantidad_cobros_no_negativa",
            ),
            models.CheckConstraint(
                condition=Q(total_esperado__gte=0),
                name="cierre_recaudacion_esperado_no_negativo",
            ),
            models.CheckConstraint(
                condition=Q(total_declarado__gte=0),
                name="cierre_recaudacion_declarado_no_negativo",
            ),
            models.CheckConstraint(
                condition=Q(
                    total_diferencia=models.F("total_declarado")
                    - models.F("total_esperado"),
                ),
                name="cierre_recaudacion_diferencia_coherente",
            ),
        ]

    def __str__(self):
        return f"Cierre {self.pk} - turno {self.turno_id} - mozo {self.mozo_id}"


class ImporteCierreRecaudacionMozo(models.Model):
    cierre = models.ForeignKey(
        CierreRecaudacionMozo,
        on_delete=models.PROTECT,
        related_name="importes",
    )
    medio = models.CharField(max_length=20, choices=CobroCuenta.Medio.choices)
    importe_esperado = models.DecimalField(max_digits=12, decimal_places=2)
    importe_declarado = models.DecimalField(max_digits=12, decimal_places=2)
    diferencia = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["cierre_id", "medio"]
        constraints = [
            models.UniqueConstraint(
                fields=["cierre", "medio"],
                name="unique_medio_por_cierre_recaudacion",
            ),
            models.CheckConstraint(
                condition=Q(medio__in=["EFECTIVO", "TRANSFERENCIA", "TARJETA"]),
                name="importe_cierre_recaudacion_medio_valido",
            ),
            models.CheckConstraint(
                condition=Q(importe_esperado__gte=0),
                name="importe_cierre_recaudacion_esperado_no_negativo",
            ),
            models.CheckConstraint(
                condition=Q(importe_declarado__gte=0),
                name="importe_cierre_recaudacion_declarado_no_negativo",
            ),
            models.CheckConstraint(
                condition=Q(
                    diferencia=models.F("importe_declarado")
                    - models.F("importe_esperado"),
                ),
                name="importe_cierre_recaudacion_diferencia_coherente",
            ),
        ]

    def __str__(self):
        return f"{self.cierre_id} - {self.medio}"


class Pedido(models.Model):
    mesa = models.ForeignKey(
        Mesa,
        on_delete=models.PROTECT,
        related_name="pedidos",
        null=True,
        blank=True,
    )

    mozo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pedidos",
    )

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="pedidos_creados",
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True,
    )

    clave_idempotencia_delivery = models.UUIDField(
        null=True, blank=True, unique=True, editable=False,
    )

    cuenta = models.ForeignKey(
        Cuenta,
        on_delete=models.PROTECT,
        related_name="pedidos",
    )

    class Meta:
        ordering = ["-fecha_creacion"]

    
    def clean(self):
        super().clean()

        if self.mozo_id and self.mozo.rol != User.Rol.MOZO:
            raise ValidationError(
                {"mozo": "El responsable debe ser un mozo."}
            )

        if self.cuenta_id:
            if self.cuenta.estado != Cuenta.Estado.ABIERTA:
                raise ValidationError(
                    {"cuenta": "No se pueden agregar pedidos a una cuenta cerrada."}
                )

            if self.mesa_id != self.cuenta.mesa_id:
                raise ValidationError(
                    {"mesa": "La mesa no coincide con la cuenta indicada."}
                )
            if self.cuenta.tipo == Cuenta.Tipo.DELIVERY and (
                self.mozo_id != self.cuenta.mozo_responsable_id
                or not self.mozo.es_delivery
            ):
                raise ValidationError(
                    {"mozo": "El responsable debe ser el usuario técnico de Delivery."}
                )

    
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Pedido {self.pk} - {self.mesa}"

    @property
    def cocina_lista(self):
        preparaciones_cocina = self.preparaciones_sectoriales.filter(
            sector__nombre__in={
                Sector.Nombre.PIZZA,
                Sector.Nombre.PLATOS,
            },
        )
        return preparaciones_cocina.exists() and not preparaciones_cocina.exclude(
            estado=PreparacionPedidoSector.Estado.LISTO,
        ).exists()

    @transaction.atomic
    def crear_aviso_retiro(self, origen, usuario):
        Cuenta.objects.select_for_update(of=("self",)).get(
            pk=self.cuenta_id,
        )
        pedido = Pedido.objects.select_for_update(of=("self",)).select_related(
            "mesa",
            "mozo",
            "cuenta",
        ).get(pk=self.pk)
        from .services import detalles_vigentes_de_origen

        if origen == AvisoRetiro.Origen.BARRA:
            descripcion = "Barra lista"
        elif origen == AvisoRetiro.Origen.COCINA:
            descripcion = "Cocina lista"
        else:
            raise ValidationError({"origen": "El origen del aviso no es válido."})

        detalles = detalles_vigentes_de_origen(pedido, origen, lock=True)
        if not detalles:
            raise ValidationError(
                "El pedido no contiene productos vigentes del origen indicado."
            )

        aviso, _ = AvisoRetiro.objects.get_or_create(
            pedido=pedido,
            origen=origen,
            defaults={
                "destinatario": (
                    None if pedido.cuenta.tipo == Cuenta.Tipo.DELIVERY else pedido.mozo
                ),
                "generado_por": usuario,
                "mensaje": f"{pedido.cuenta.identificacion} — {descripcion}",
            },
        )
        return aviso


class AvisoCargaBarra(models.Model):
    pedido = models.OneToOneField(
        Pedido,
        on_delete=models.CASCADE,
        related_name="aviso_carga_barra",
    )

    destinatario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="avisos_carga_barra",
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_creacion"]


class DetallePedido(models.Model):
    pedido = models.ForeignKey(
        Pedido,
        on_delete=models.PROTECT,
        related_name="detalles",
    )

    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        related_name="detalles_pedido",
    )

    cantidad = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    precio_unitario = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    sector_destino = models.ForeignKey(
        Sector,
        on_delete=models.PROTECT,
        related_name="detalles_pedido",
    )

    def clean(self):
        super().clean()

        if self.producto_id:
            if not self.producto.activo:
                raise ValidationError(
                    {"producto": "El producto está inactivo."}
                )

            if not self.producto.categoria.activo:
                raise ValidationError(
                    {
                        "producto": (
                            "La categoría del producto está inactiva."
                        )
                    }
                )

    def save(self, *args, **kwargs):
        if self._state.adding and self.producto_id:
            self.precio_unitario = self.producto.precio
            self.sector_destino = self.producto.sector_destino

        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def subtotal(self):
        return self.cantidad * self.precio_unitario

    def __str__(self):
        return f"{self.cantidad} x {self.producto.nombre}"


class SolicitudCancelacionDetalle(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ACEPTADA = "ACEPTADA", "Aceptada"
        RECHAZADA = "RECHAZADA", "Rechazada"

    detalle = models.ForeignKey(
        DetallePedido,
        on_delete=models.PROTECT,
        related_name="solicitudes_cancelacion",
    )
    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="solicitudes_cancelacion_detalle",
    )
    cantidad = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    motivo = models.TextField()
    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resoluciones_cancelacion_detalle",
    )
    fecha_resolucion = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["fecha_solicitud", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="solicitud_cancelacion_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return (
            f"Solicitud {self.pk} · detalle {self.detalle_id} "
            f"· {self.cantidad} · {self.estado}"
        )


class LecturaNotificacionCancelacion(models.Model):
    solicitud = models.ForeignKey(
        SolicitudCancelacionDetalle,
        on_delete=models.CASCADE,
        related_name="lecturas_notificacion",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lecturas_notificaciones_cancelacion",
    )
    leido_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["solicitud", "usuario"],
                name="unique_lectura_notificacion_cancelacion",
            ),
        ]


class PreparacionPedidoSector(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        EN_PREPARACION = "EN_PREPARACION", "En preparación"
        LISTO = "LISTO", "Listo"

    class EstadoTicket(models.TextChoices):
        HISTORICO = "HISTORICO", "Anterior al sistema de tickets"
        PENDIENTE = "PENDIENTE", "Pendiente"
        ENVIANDO = "ENVIANDO", "Enviando"
        INCIERTO = "INCIERTO", "Resultado incierto"
        IMPRESO = "IMPRESO", "Impreso"
        OMITIDO = "OMITIDO", "Sin impresión"

    pedido = models.ForeignKey(
        Pedido,
        on_delete=models.CASCADE,
        related_name="preparaciones_sectoriales",
    )

    sector = models.ForeignKey(
        Sector,
        on_delete=models.PROTECT,
        related_name="preparaciones_pedido",
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True,
    )

    estado_ticket = models.CharField(
        max_length=12, choices=EstadoTicket.choices, default=EstadoTicket.PENDIENTE,
    )
    ticket_intento = models.UUIDField(null=True, blank=True, editable=False)
    ticket_contenido = models.JSONField(null=True, blank=True, editable=False)
    ticket_revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="tickets_revisados",
    )
    ticket_revisado_en = models.DateTimeField(null=True, blank=True)
    ticket_revision = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["pedido_id", "sector__nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["pedido", "sector"],
                name="unique_preparacion_pedido_sector",
            ),
        ]

    def transicionar_a(self, nuevo_estado):
        transiciones = {
            self.Estado.PENDIENTE: self.Estado.EN_PREPARACION,
            self.Estado.EN_PREPARACION: self.Estado.LISTO,
        }

        if (
            self.estado == self.Estado.LISTO
            and nuevo_estado == self.Estado.LISTO
        ):
            return

        if (
            self.sector.nombre == Sector.Nombre.BARRA
            and self.estado == self.Estado.PENDIENTE
            and nuevo_estado == self.Estado.LISTO
        ):
            self.estado = nuevo_estado
            self.save(update_fields=["estado"])
            return

        if transiciones.get(self.estado) != nuevo_estado:
            raise ValidationError(
                {
                    "estado": (
                        f"No se puede pasar de {self.estado} "
                        f"a {nuevo_estado}."
                    )
                }
            )

        self.estado = nuevo_estado
        self.save(update_fields=["estado"])

    def __str__(self):
        return f"Preparación del pedido {self.pedido_id} - {self.sector}"


class AvisoRetiro(models.Model):
    class Origen(models.TextChoices):
        BARRA = "BARRA", "Barra"
        COCINA = "COCINA", "Cocina"

    pedido = models.ForeignKey(
        Pedido,
        on_delete=models.CASCADE,
        related_name="avisos_retiro",
    )

    origen = models.CharField(
        max_length=10,
        choices=Origen.choices,
        null=True,
        blank=True,
    )

    destinatario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="avisos_retiro",
        null=True,
        blank=True,
    )

    generado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="avisos_retiro_generados",
    )

    mensaje = models.CharField(max_length=100)

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    leido_en = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-fecha_creacion"]
        constraints = [
            models.UniqueConstraint(
                fields=["pedido", "origen"],
                name="unique_aviso_retiro_por_pedido_origen",
            ),
            models.UniqueConstraint(
                fields=["pedido"],
                condition=models.Q(origen__isnull=True),
                name="unique_aviso_retiro_ambiguo_por_pedido",
            ),
        ]
