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

## Cierre general del turno

En Mesas, BARRA revisa el turno abierto y confirma primero los cierres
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
mozo responsable, por lo que no se suman nuevamente. Delivery aún no tiene
registro de cobros propio y no está incluido.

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