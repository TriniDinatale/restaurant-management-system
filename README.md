# Restaurant Management System

Sistema web de gestión desarrollado para la operación de un restaurante real.

## Objetivo

Centralizar la gestión de pedidos, comandas, turnos, ventas y caja mediante una aplicación web accesible desde dispositivos móviles.

## MVP

- Gestión de usuarios y roles.
- Turnos por sector.
- Gestión de mesas.
- Gestión de productos y categorías.
- Pedidos de salón.
- Pedidos de delivery desde barra.
- Comandas separadas por Pizza, Platos y Barra.
- Asignación de comandas a empleados.
- Coordinación de comandas compartidas.
- Notificaciones en tiempo real.
- Notificaciones Web Push.
- Avisos al mozo cuando una comanda está lista.
- Ventas por mozo y turno.
- Detalle de mesas cobradas.
- Ventas de delivery.
- Caja.
- Movimientos y pagos a proveedores.
- Reportes administrativos.

## Tecnologías previstas

### Backend
- Python
- Django
- Django REST Framework
- PostgreSQL

### Frontend
- React

### Infraestructura
- Docker
- Docker Compose

### Comunicación
- REST API
- WebSockets
- Web Push

## Estado del proyecto

En desarrollo.

## Configuración de una instalación nueva

Copiar `.env.example` a `.env` y `backend/.env.example` a `backend/.env`.
El primero configura PostgreSQL y el usuario administrativo; el segundo
configura Django y su usuario restringido. Usar contraseñas distintas y una
clave Django únicas, y mantener ambos archivos fuera de Git. Los dos archivos
deben indicar la misma base y el host `db`. Compose usa `backend/.env` para
el servicio web; `restart: unless-stopped` reinicia ese servicio salvo que se
lo detenga manualmente.

Para una base nueva, iniciar PostgreSQL con `docker compose up -d db` y aplicar
las migraciones con el usuario administrativo, sin cambiar el entorno habitual
del backend:

```shell
docker compose run --rm --no-deps --env-from-file .env backend python manage.py migrate
```

Crear el usuario restringido y otorgar permisos después de migrar. Por ejemplo,
conectar como administrador a la base nueva mediante
`docker compose exec db sh -c 'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'`
y ejecutar lo siguiente, adaptando el nombre de la base si es distinto:

```sql
CREATE ROLE restaurant_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
GRANT CONNECT ON DATABASE restaurant_db TO restaurant_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO restaurant_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO restaurant_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO restaurant_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO restaurant_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO restaurant_app;
```

En `psql`, asignar la contraseña mediante `\password restaurant_app` y colocar
esa misma contraseña en `backend/.env`. Los permisos predeterminados se aplican
a objetos creados posteriormente por el mismo usuario que ejecutó ese SQL;
si otro usuario realiza migraciones, revisar y conceder los permisos necesarios.
Después iniciar el backend con `docker compose up -d backend`. El usuario de
ejecución no debe ser propietario de la base ni de las tablas, pertenecer al
rol administrativo ni tener privilegios de creación de esquemas.

Estos pasos son para una instalación nueva: no recrear roles ni volúmenes de
una instalación existente. Cambiar `.env` no actualiza automáticamente las
credenciales ya guardadas en un volumen PostgreSQL. El servidor de desarrollo
de Compose no constituye una configuración de producción.

## Plano y carga de mesas

El plano general usa posiciones fijas por zona y número; la selección sigue
usando el ID de mesa. Se muestran aparte las mesas sin posición configurada.
En móviles se muestra el bar completo; se puede ampliar, elegir una zona y
desplazar el plano para seleccionar las mesas con precisión. Las posiciones son aproximadas:
deben contrastarse con el croquis antes de la carga. Se declaran 39 mesas en
salón, 16 en Vereda Alem, 20 en Vereda San Martín y 14 en Calle San Martín:
89 en total.

La migración `0020_mesa_calle_san_martin` amplía el campo de zona; no crea
mesas ni cambia IDs. Aplicarla requiere autorización y respaldo previo.
La carga nunca se ejecuta en migraciones ni al iniciar Django. Para revisar,
ejecutar desde el backend:

```shell
python manage.py preparar_mesas_plano
```

El comando muestra declaradas, existentes, faltantes, extras y duplicados,
y por defecto solo lee. Para escribir, primero restaurar el respaldo completo
de la base en un entorno aislado y verificarlo independientemente; calcular
el SHA-256 del archivo verificado y confirmar nombre de base y migración.
Luego, únicamente con autorización, usar `--aplicar --respaldo RUTA
--sha256 HASH --base-respaldada NOMBRE --confirmar-restauracion`. El archivo
debe estar accesible desde el proceso Django. El comando comprueba el hash y
exige la confirmación de restauración; no puede comprobar por sí solo que la
restauración haya sido completa ni que el respaldo siga actualizado. Solo
agrega pares faltantes, dentro de una transacción.

## Cierre general del turno

En **Recaudación**, BARRA revisa el turno abierto y confirma primero los cierres
individuales de los mozos que registraron cobros. Los mozos sin cobros ni
cuentas pendientes no necesitan un cierre en cero. Al abrir un turno, la caja
inicial es opcional y, si queda vacía, se registra en cero. En cada arqueo
individual los tres medios muestran `0,00` como referencia; los campos que
queden vacíos se declaran en cero. BARRA ingresa los importes recibidos y
confirma el cierre. Luego, en **Turno general**,
BARRA revisa los totales calculados a partir de los cierres individuales y
confirma el cierre general sin volver a declarar importes. La recaudación
esperada corresponde a los cobros del turno; la caja inicial se muestra por
separado. Se registran diferencias de declarado menos esperado.

Las cargas de Barra a cuentas de mesa forman parte del cobro y cierre del
mozo responsable, por lo que no se suman nuevamente. Los cobros DELIVERY se
asocian al usuario técnico y se incorporan mediante su cierre individual.

## DELIVERY: registro y cobro

La API de BARRA permite crear una cuenta y su primer pedido juntos mediante
`POST /api/pedidos/delivery/cuentas/`, con `clave_idempotencia` UUID y
`detalles` (lista de `producto` y `cantidad`). Para agregar productos se usa
`POST /api/pedidos/delivery/cuentas/<id>/pedidos/` con el mismo formato y una
clave nueva. Un reintento idéntico con la misma clave devuelve el pedido
original; la clave no puede reutilizarse con otros datos u otro operador.
`GET /api/pedidos/delivery/cuentas/` lista las cuentas abiertas y
`GET /api/pedidos/delivery/cuentas/<id>/` muestra su consumo.
`POST /api/pedidos/delivery/cuentas/<id>/cobrar/` usa el mismo formato de
cobro que las cuentas de salón: `clave_idempotencia`, `total_esperado` e
`importes` por medio. Exige turno abierto, preparación de BARRA lista y
recepción de cocina confirmada por BARRA cuando corresponda; registra el
cobro y cierra la cuenta en una sola transacción. Un reintento idéntico
devuelve el cobro existente.

Antes de habilitar los endpoints, un administrador debe aplicar las migraciones
autorizadas y configurar manualmente un único usuario técnico `delivery`: rol
MOZO, sector SALÓN, `es_delivery=True`, inactivo, sin privilegios de staff ni
superusuario y con contraseña inutilizable. No se crea automáticamente. El
usuario de BARRA real queda registrado en cada pedido. El modelo de cobro
actual registra al responsable técnico, pero no al operador de BARRA que cobró.

BARRA puede operar DELIVERY desde su página del menú lateral. Ante
un envío o cobro sin respuesta, debe reintentar la operación guardada en la
misma sesión del navegador, sin crear otra. Los paneles existentes de BARRA
permiten confirmar preparación y recepción; el servidor valida esas condiciones
al cobrar.

Al ingresar, BARRA accede a **Preparación y retiros**. El menú lateral enlaza
Mesas, Delivery, Turnos, Recaudación y Cancelaciones. En Cocina se muestra la
recepción pendiente; el sistema no informa un estado digital de preparación
de cocina.

## Tickets de preparación

Cada pedido nuevo con productos de PIZZA o PLATOS tiene una única comanda de
COCINA, con los productos agrupados por sector. BARRA trabaja en pantalla y
sus productos no se imprimen. SALÓN y DELIVERY comparten la misma fila para
una única impresora. El orden es el de asignación serializada del identificador
del pedido en PostgreSQL, no el instante físico de llegada HTTP: el despacho
espera también a los pedidos todavía no confirmados de ambos sectores.
El panel previo de preparaciones conserva su orden visual por fecha; el
despacho de tickets utiliza el orden de aceptación serializado.
Las preparaciones existentes al aplicar la migración quedan como `HISTORICO`
y no se despachan automáticamente.

BARRA puede consultar `GET /api/pedidos/tickets/`. Una cancelación pendiente
de cocina bloquea el despacho de esa comanda; el contenido al iniciar el envío
usa las cantidades vigentes. Una cancelación posterior al envío debe
comunicarse físicamente a cocina.

El futuro adaptador debe invocar `imprimir_siguiente_ticket(imprimir)`:
recibe contenido e identificador de intento y debe devolver `True` únicamente
si el mecanismo confirma la impresión; `False` indica resultado incierto.
El despacho debe iniciarse fuera de cualquier transacción externa, para
confirmar la reserva antes de enviar el ticket a la impresora.
La excepción se propaga y deja el intento incierto. Un proceso interrumpido
puede dejarlo en `ENVIANDO`; tanto este estado como `INCIERTO` bloquean todas
las comandas posteriores de cocina. No se realiza impresión física en esta etapa.

Tras detener el envío y revisar físicamente impresora y papel, BARRA puede
usar `POST /api/pedidos/tickets/<id>/revision/` con `accion` `REINTENTAR` o
`NO_REIMPRIMIR` y `observaciones` obligatorias. La segunda opción registra
`OMITIDO`, no `IMPRESO`. No autorizar un reintento mientras el envío anterior
pueda todavía imprimirse; el sistema no controla la cola física de la impresora.

## Historial de recaudación

En el panel de ADMINISTRADOR se selecciona una fecha de apertura en el horario
del restaurante y se consultan los turnos agrupados por tipo, con sus cierres
individuales, en modo de solo lectura. Cada grupo se pagina por separado.
Los importes de turnos abiertos son parciales; en turnos cerrados se muestra
el cierre general guardado. Los turnos anteriores sin ese registro indican
que la recaudación histórica no está disponible, sin reconstruirla. En el
detalle se identifican los mozos con cierres o cobros vinculados al turno;
no se puede reconstruir la participación de otros mozos sin esa vinculación.

No se puede cerrar mientras haya cuentas abiertas o sin cobro, incluso sin
responsable, ni mientras falte un cierre individual requerido. Las cuentas
históricas sin responsable requieren resolución administrativa según las
reglas existentes de cobro. Al confirmar, se conserva el arqueo y se habilita
la apertura de otro turno.

La persistencia del cierre general requiere aplicar la migración
`pedidos.0017_turno_cierre_general` con el procedimiento y rol autorizados
para migraciones antes de habilitar esta versión.