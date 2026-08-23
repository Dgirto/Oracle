---
name: oracle
description: >
  Usa la librería ruvic_oracle_connector para consultar bases de datos
  Oracle en modo solo lectura - listar tablas (list_tables), leer datos
  (read_table), obtener estadísticas de tablas (table_stats) y analizar el
  plan de ejecución de un query sin ejecutarlo con EXPLAIN PLAN
  (explain_query). Úsala cuando el usuario pida consultar, explorar o
  analizar una base de datos Oracle.
triggers:
- oracle
- oracledb
- pl/sql
- base de datos
- consultar tabla
- explain plan
---

# Conector Oracle (ruvic_oracle_connector)

Librería Python de solo lectura para Oracle Database (12c o superior). Está **preinstalada en el runtime** cuando el conector está configurado (si no, instálala con `pip install git+https://github.com/Dgirto/Oracle.git#subdirectory=lib`). Usa el modo *thin* de `oracledb`: no requiere Oracle Client instalado.

## Regla crítica de credenciales

El código generado **NUNCA hardcodea credenciales**. Siempre se leen de variables de entorno, disponibles cuando el conector `oracle` está configurado:

| Variable | Contenido |
|----------|-----------|
| `RUVIC_ORACLE_HOST` | Host del servidor |
| `RUVIC_ORACLE_PORT` | Puerto (default 1521) |
| `RUVIC_ORACLE_SERVICE_NAME` | Service name del listener (ej. `ORCLPDB1`) |
| `RUVIC_ORACLE_USERNAME` | Usuario |
| `RUVIC_ORACLE_PASSWORD` | Contraseña |
| `RUVIC_ORACLE_USE_TCPS` | (opcional) `true` para TCPS — obligatorio en Autonomous Database / OCI |
| `RUVIC_ORACLE_CONNECT_TIMEOUT` | (opcional) timeout en segundos |

Si estas variables NO existen, el conector no está configurado: no generes código que lo use; indica al usuario que lo configure en **Settings → Conectores**.

## Conexión (siempre igual)

```python
from ruvic_oracle_connector import OracleClient

client = OracleClient()  # lee RUVIC_ORACLE_* del entorno automáticamente
```

## Capacidad 1 — Listar tablas

```python
tables = client.list_tables()  # default: esquema del usuario conectado
for t in tables:
    print(f"{t['schema']}.{t['table']}: ~{t['rows_estimate']} filas")
```

`rows_estimate` viene de las estadísticas del optimizador y puede ser `None` si nunca se han recolectado (`DBMS_STATS`).

## Capacidad 2 — Leer una tabla

```python
rows = client.read_table("clientes", limit=50)
for row in rows:
    print(row)  # cada fila es un dict {COLUMNA: valor} (columnas en MAYÚSCULAS)
```

## Capacidad 3 — Estadísticas de una tabla

```python
stats = client.table_stats("ventas")
print(f"Filas: {stats['row_count']}, Tamaño: {stats['total_size']}")
for col in stats["columns"]:
    print(f"  {col['name']}: {col['type']} (nullable={col['nullable']})")
```

`total_size` puede ser `"N/D"` si el usuario no tiene visibilidad de los segmentos de otro esquema.

## Capacidad 4 — EXPLAIN PLAN de un query (sin ejecutarlo)

```python
plan = client.explain_query("SELECT * FROM ventas WHERE anio = 2026")
print(f"Costo estimado: {plan['total_cost']}")
print(f"Filas estimadas: {plan['estimated_rows']}")
print(plan["plan_text"])  # plan legible en formato DBMS_XPLAN
```

`explain_query` usa `EXPLAIN PLAN FOR` y solo acepta sentencias `SELECT`: el query nunca se ejecuta ni modifica datos.

## Manejo de errores

```python
from ruvic_oracle_connector import (
    OracleAuthError, OracleDataError, OracleNetworkError,
)

try:
    rows = client.read_table("pedidos")
except OracleAuthError:
    print("Credenciales o privilegios inválidos — revisa la configuración del conector")
except OracleNetworkError:
    print("No se pudo alcanzar el servidor — revisa host/puerto/red")
except OracleDataError as e:
    print(f"Error de datos: {e}")  # ej. la tabla no existe
```

## Comportamiento conversacional

### Cuándo pedir aclaración (y cuándo NO)

Pide aclaración únicamente cuando la consulta requiere filtrar por una entidad
específica (ej. un cliente), el usuario no la nombró ni dio nada que la
identifique, y existe más de una posible. En cualquier otro caso, responde
directo — nunca preguntes "de más".

| Situación | ¿Preguntar? |
|---|---|
| El usuario pide una agregación, ranking o promedio ("¿cuál cliente compró más?", "total del mes") | No — el sistema lo calcula solo, sin necesitar que el usuario elija nada |
| El usuario pide datos de "el cliente" sin decir cuál, y hay varios posibles | Sí — pregunta cuál, mostrando las opciones disponibles si las tienes a mano |
| El usuario nombra la entidad, exacta o aproximada (ej. "empresa cinco" en vez de "Empresa 5") | No — resuélvelo por coincidencia razonable, no pidas que lo repita exacto |
| El usuario nombra una entidad que no existe en los datos | No es ambigüedad — dilo explícito ("Empresa 25 no existe entre los registros") y muestra qué valores sí hay; nunca respondas con un total en 0 o cualquier cifra que sugiera que el registro existe pero está vacío |

### Sugerencias de seguimiento

Después de responder, ofrece una sugerencia de seguimiento solo si deja algo
útil sin resolver — no la agregues en cada respuesta, se vuelve ruido. Ejemplo:
si mostraste el total de un cliente, puede tener sentido ofrecer comparar
contra el promedio general; si ya mostraste un ranking completo, no sugieras
nada más, la respuesta ya está completa.

## Buenas prácticas al generar código

1. Lee credenciales SOLO de las variables `RUVIC_ORACLE_*` (el constructor de `OracleClient` ya lo hace).
2. Nunca imprimas `RUVIC_ORACLE_PASSWORD` en logs ni en la salida.
3. La librería es de SOLO LECTURA: no intentes INSERT/UPDATE/DELETE con ella.
4. Usa `limit` razonable en `read_table` (default 100) para no traer tablas enteras.
5. Para analizar rendimiento de un query usa `explain_query`, nunca lo ejecutes directamente.
6. Oracle normaliza identificadores a MAYÚSCULAS: las claves de los dicts retornados vienen en mayúsculas (`row['NOMBRE']`, no `row['nombre']`).
