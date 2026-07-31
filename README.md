# Conector Oracle (CON-019)

Conector Ruvic de solo lectura para Oracle Database. Permite listar tablas,
leer datos con límite, obtener estadísticas de tablas y analizar el plan de
ejecución de un query con EXPLAIN PLAN sin ejecutarlo.

## Instalación

```bash
pip install git+https://github.com/Dgirto/Oracle.git#subdirectory=lib
```

Python 3.10+. Dependencia única: `oracledb>=2.0,<4.0` en modo **thin**
(protocolo nativo en Python puro — NO requiere instalar Oracle Instant
Client ni ninguna librería del sistema en el runtime).

Soporta Oracle Database 12.1 o superior (incluye XE, Standard, Enterprise,
Autonomous/OCI, RDS for Oracle).

## Permisos requeridos en el servidor

Crea un usuario dedicado de solo lectura:

```sql
-- Conectado como administrador (ej. SYSTEM) a la PDB correspondiente
CREATE USER ruvic_reader IDENTIFIED BY "CAMBIA_ESTA_CONTRASEÑA";
GRANT CREATE SESSION TO ruvic_reader;

-- Por cada tabla a exponer (o usa un rol):
GRANT SELECT ON esquema.tabla TO ruvic_reader;
```

- `CREATE SESSION`: necesario para conectarse.
- `SELECT` sobre las tablas a exponer: necesario para `db.read`, `db.stats`
  y `db.explain`.
- `PLAN_TABLE` (sinónimo público que apunta a una global temporary table)
  está disponible para cualquier usuario por defecto; `db.explain` no
  requiere permisos adicionales.
- Las vistas `all_tables` / `all_tab_columns` muestran automáticamente solo
  los objetos sobre los que el usuario tiene privilegios.
- No se otorgan permisos de escritura ni administración.

## Oracle Autonomous Database (OCI)

Autonomous Database exige conexiones cifradas (Oracle Net sobre TLS,
protocolo TCPS) — una conexión TCP plana es rechazada por el servidor
(el driver falla con `DPY-4011: the database or network closed the
connection`, no con un error de autenticación). Para conectarte a una
Autonomous Database:

- Activá **`RUVIC_ORACLE_USE_TCPS=true`** (campo "Usar TCPS" en el
  formulario).
- En la instancia, configurá **Tipo de acceso** con una lista de
  control de acceso (ACL) que permita las IPs necesarias, y en
  **Autenticación TLS mutua (mTLS)** elegí **"No necesario"** (esto
  requiere primero tener una ACL configurada) — así te conectás con
  usuario/contraseña normales, sin necesitar el wallet.
- Usá los valores de la cadena de conexión con **Autenticación TLS =
  "TLS"** (no "TLS mutua") en la pestaña "Conexión de base de datos":
  host, puerto `1521` y el `service_name` (ej. el nivel `_tp`).

## Variables de entorno (`RUVIC_ORACLE_*`)

| Variable | Obligatoria | Descripción |
|----------|-------------|-------------|
| `RUVIC_ORACLE_HOST` | Sí | Host del servidor |
| `RUVIC_ORACLE_PORT` | No (default `1521`) | Puerto del listener |
| `RUVIC_ORACLE_SERVICE_NAME` | Sí | Service name (ej. `XEPDB1`, `ORCLPDB1`, o el de Autonomous Database) — no el SID |
| `RUVIC_ORACLE_USERNAME` | Sí | Usuario |
| `RUVIC_ORACLE_PASSWORD` | Sí | Contraseña |
| `RUVIC_ORACLE_USE_TCPS` | No (default `false`) | `true` para TCPS (obligatorio en Autonomous Database / OCI) |
| `RUVIC_ORACLE_CONNECT_TIMEOUT` | No (default `10`) | Timeout de conexión en segundos |

## Pruebas locales

Con un Oracle accesible (ej. Oracle XE 21c local, o el contenedor
`gvenzl/oracle-xe` en Docker):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ./lib

export RUVIC_ORACLE_HOST=localhost
export RUVIC_ORACLE_PORT=1521
export RUVIC_ORACLE_SERVICE_NAME=XEPDB1
export RUVIC_ORACLE_USERNAME=ruvic_reader
export RUVIC_ORACLE_PASSWORD=CambiaEstaClave123!

python test_connection.py
python validate_local.py
```

Prueba también los casos de error (contraseña incorrecta, host inalcanzable,
service name inexistente, tabla inexistente) y verifica que los mensajes
sean claros.

## Notas de integración

- **Modo thin**: la librería usa `oracledb` sin Oracle Client. Si el
  servidor exige características solo disponibles en modo thick (ej.
  algunos wallets/TCPS antiguos), se necesitaría Instant Client en el
  runtime — no es el caso para instalaciones estándar.
- **Identificadores en MAYÚSCULAS**: Oracle normaliza los nombres no
  citados a mayúsculas. El conector hace lo mismo (`clientes` →
  `CLIENTES`) y las claves de los dicts retornados vienen en mayúsculas.
- **`ORA-00942` ambiguo por diseño**: Oracle responde lo mismo cuando una
  tabla no existe y cuando el usuario no tiene ningún privilegio sobre
  ella (no revela existencia). Los mensajes del conector cubren ambas
  posibilidades.
- **`explain_query`** escribe el plan en `PLAN_TABLE`, que es una global
  temporary table privada de la sesión: no deja rastro ni requiere
  limpieza; el query analizado nunca se ejecuta.
- `rows_estimate` de `list_tables` proviene de `all_tables.num_rows`
  (estadísticas del optimizador) y puede ser `NULL` si nunca se ha corrido
  `DBMS_STATS.GATHER_TABLE_STATS`.
