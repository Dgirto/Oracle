"""Cliente de solo lectura para Oracle Database.

Capacidades:
- list_tables():      listar tablas de un esquema.
- read_table():       leer filas de una tabla con límite.
- table_stats():      estadísticas de una tabla (filas, tamaño, columnas).
- explain_query():    EXPLAIN PLAN de un query SIN ejecutarlo.

Las credenciales SIEMPRE provienen de variables de entorno RUVIC_ORACLE_*
(ver config.OracleConfig.from_env). Prohibido hardcodearlas.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import oracledb

from .config import OracleConfig
from .exceptions import (
    OracleAuthError,
    OracleConnectorError,
    OracleDataError,
    OracleNetworkError,
)
from .logging_utils import get_logger

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$#]*$")
_STRING_LITERAL_RE = re.compile(r"'(?:[^']|'')*'")


def _has_multiple_statements(sql: str) -> bool:
    """Detecta un ';' que separa sentencias reales, ignorando los que
    aparecen dentro de literales de texto (ej. WHERE nota = 'a; b')."""
    return ";" in _STRING_LITERAL_RE.sub("", sql)

# Códigos ORA-/DPY- que el conector clasifica. Cualquier código no
# reconocido durante una consulta cae a OracleDataError con el mensaje
# del servidor (nunca se relanza la excepción cruda del driver).
_AUTH_CODES = {
    "ORA-01017",  # usuario/contraseña inválidos
    "ORA-28000",  # cuenta bloqueada
    "ORA-01045",  # sin privilegio CREATE SESSION
}
_PERMISSION_CODES = {
    "ORA-01031",  # privilegios insuficientes
}
_MISSING_OBJECT_CODES = {
    # Oracle usa el mismo código cuando la tabla no existe Y cuando el
    # usuario no tiene ningún privilegio sobre ella (no revela existencia).
    "ORA-00942",
}
_SERVICE_CODES = {
    "ORA-12514",  # el listener no conoce el service_name
    "ORA-12505",  # SID desconocido
    "DPY-6001",   # oracledb (thin): "Service ... is not registered with the listener"
}


def _error_codes(exc: Exception) -> set[str]:
    """Extrae todos los códigos 'ORA-nnnnn' / 'DPY-nnnn' presentes en una
    excepción oracledb.

    El driver suele envolver el código real de la causa (ej. "DPY-6001:
    Service ... not registered with the listener") dentro de un mensaje
    genérico de más alto nivel (ej. "DPY-6005: cannot connect to
    database"). Por eso se buscan todas las apariciones en el texto
    completo en vez de solo el primer código (`full_code`).
    """
    codes = set(re.findall(r"(?:ORA|DPY)-\d+", str(exc)))
    args = getattr(exc, "args", None)
    if args:
        full_code = getattr(args[0], "full_code", None)
        if full_code:
            codes.add(str(full_code))
    return codes


def _error_code(exc: Exception) -> str:
    """Retorna un único código representativo (compatibilidad)."""
    codes = _error_codes(exc)
    return next(iter(codes), "")


def _wrap_query_error(exc: Exception, not_found_message: str) -> OracleConnectorError:
    """Traduce un error del driver ocurrido durante una consulta a una
    excepción propia, sin dejar escapar nunca el tipo crudo del driver."""
    codes = _error_codes(exc)
    if codes & _PERMISSION_CODES:
        return OracleAuthError(
            "El usuario no tiene privilegio suficiente para esa operación. "
            "Revisa los GRANT en el servidor."
        )
    if codes & _MISSING_OBJECT_CODES:
        return OracleDataError(not_found_message)
    return OracleDataError(f"Error de datos ({_error_code(exc)}): {exc}")


def _human_size(num_bytes: int | None) -> str:
    """Convierte bytes a un tamaño legible (ej. "12.0 MB")."""
    if not num_bytes:
        return "N/D"
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _validate_identifier(name: str, kind: str) -> str:
    """Valida nombres de tabla/esquema para evitar inyección SQL y los
    normaliza a MAYÚSCULAS (convención por defecto de Oracle)."""
    if not isinstance(name, str) or not _IDENTIFIER_RE.match(name):
        raise OracleDataError(
            f"Nombre de {kind} inválido: {name!r}. "
            "Solo se permiten letras, números, guion bajo, $ y #."
        )
    return name.upper()


def _validate_limit(limit: Any, max_limit: int) -> int:
    """Convierte y acota `limit`, sin dejar escapar TypeError/ValueError crudos."""
    try:
        return max(1, min(int(limit), max_limit))
    except (TypeError, ValueError) as exc:
        raise OracleDataError(
            f"limit inválido: {limit!r}. Debe ser un número entero."
        ) from exc


class OracleClient:
    """Cliente de solo lectura para Oracle Database.

    Args:
        config: configuración de conexión. Si se omite, se lee de las
            variables de entorno RUVIC_ORACLE_* (comportamiento estándar
            en el runtime de la plataforma).

    Ejemplo:
        >>> client = OracleClient()          # lee RUVIC_ORACLE_* del entorno
        >>> client.list_tables()
        [{'schema': 'VENTAS', 'table': 'CLIENTES', 'rows_estimate': 1520}]
    """

    def __init__(self, config: OracleConfig | None = None) -> None:
        self.config = config or OracleConfig.from_env()
        self._logger = get_logger()

    # ------------------------------------------------------------------ #
    # Conexión
    # ------------------------------------------------------------------ #

    def _connect(self):
        try:
            return oracledb.connect(
                user=self.config.username,
                password=self.config.password,
                host=self.config.host,
                port=self.config.port,
                service_name=self.config.service_name,
                protocol="tcps" if self.config.use_tcps else "tcp",
                tcp_connect_timeout=self.config.connect_timeout,
            )
        except oracledb.Error as exc:
            codes = _error_codes(exc)
            if codes & _AUTH_CODES:
                raise OracleAuthError(
                    "Autenticación fallida: usuario o contraseña inválidos, "
                    "cuenta bloqueada, o sin privilegio de conexión."
                ) from exc
            if codes & _SERVICE_CODES:
                raise OracleDataError(
                    f"El service name {self.config.service_name!r} no existe "
                    "en el listener. Verifica el nombre del servicio."
                ) from exc
            raise OracleNetworkError(
                f"No se pudo conectar a {self.config.host}:{self.config.port} "
                f"(timeout {self.config.connect_timeout}s). Verifica host, puerto "
                "y acceso de red."
            ) from exc
        except OSError as exc:
            # El driver thin puede lanzar excepciones de socket crudas
            # (gaierror, ConnectionRefusedError, timeout) que no heredan de
            # oracledb.Error, p. ej. cuando el host no resuelve por DNS.
            raise OracleNetworkError(
                f"No se pudo conectar a {self.config.host}:{self.config.port} "
                f"(timeout {self.config.connect_timeout}s). Verifica host, puerto "
                "y acceso de red."
            ) from exc

    def ping(self) -> bool:
        """Verifica la conexión ejecutando SELECT 1 FROM DUAL.

        Returns:
            True si la conexión funciona.

        Raises:
            OracleAuthError / OracleNetworkError / OracleDataError según el fallo.
        """
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM DUAL")
            cur.fetchone()
            cur.close()
        finally:
            conn.close()
        self._logger.info("Ping exitoso a %s:%s", self.config.host, self.config.port)
        return True

    # ------------------------------------------------------------------ #
    # Capacidad 1: listar tablas
    # ------------------------------------------------------------------ #

    def list_tables(self, schema: str | None = None) -> list[dict[str, Any]]:
        """Lista las tablas de un esquema con su conteo estimado de filas.

        Args:
            schema: esquema/owner a inspeccionar (default: el usuario
                configurado en RUVIC_ORACLE_USERNAME).

        Returns:
            Lista de dicts: {"schema", "table", "rows_estimate"}.
            rows_estimate proviene de las estadísticas del optimizador
            (puede ser None si nunca se han recolectado).

        Ejemplo:
            >>> client.list_tables()
            [{'schema': 'VENTAS', 'table': 'CLIENTES', 'rows_estimate': 89123}]
        """
        owner = _validate_identifier(schema or self.config.username, "esquema")
        query = """
            SELECT owner, table_name, num_rows
            FROM all_tables
            WHERE owner = :owner
            ORDER BY table_name
        """
        conn = self._connect()
        try:
            cur = conn.cursor()
            try:
                cur.execute(query, owner=owner)
                rows = [
                    {"schema": row[0], "table": row[1], "rows_estimate": row[2]}
                    for row in cur.fetchall()
                ]
            except oracledb.Error as exc:
                raise _wrap_query_error(
                    exc, f'El esquema "{owner}" no existe o no es visible.'
                ) from exc
            cur.close()
        finally:
            conn.close()
        self._logger.info("Se listaron %d tablas del esquema %s", len(rows), owner)
        return rows

    # ------------------------------------------------------------------ #
    # Capacidad 2: leer una tabla
    # ------------------------------------------------------------------ #

    def read_table(
        self,
        table: str,
        schema: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Lee filas de una tabla como lista de diccionarios.

        Args:
            table: nombre de la tabla.
            schema: esquema/owner (default: el usuario configurado).
            limit: máximo de filas a retornar (default 100, máximo 10000).

        Returns:
            Lista de dicts, una entrada por fila.

        Ejemplo:
            >>> client.read_table("clientes", limit=5)
            [{'ID': 1, 'NOMBRE': 'ACME', ...}, ...]
        """
        table_u = _validate_identifier(table, "tabla")
        owner = _validate_identifier(schema or self.config.username, "esquema")
        limit = _validate_limit(limit, 10_000)
        query = f'SELECT * FROM "{owner}"."{table_u}" WHERE ROWNUM <= :max_rows'
        conn = self._connect()
        try:
            cur = conn.cursor()
            try:
                cur.execute(query, max_rows=limit)
                columns = [d[0] for d in cur.description]
                rows = [dict(zip(columns, row)) for row in cur.fetchall()]
            except oracledb.Error as exc:
                raise _wrap_query_error(
                    exc,
                    f'La tabla "{owner}"."{table_u}" no existe o el usuario '
                    "no tiene ningún privilegio sobre ella (falta GRANT SELECT).",
                ) from exc
            cur.close()
        finally:
            conn.close()
        self._logger.info(
            'Leídas %d filas de "%s"."%s" (limit=%d)', len(rows), owner, table_u, limit
        )
        return rows

    # ------------------------------------------------------------------ #
    # Capacidad 3: estadísticas de una tabla
    # ------------------------------------------------------------------ #

    def table_stats(self, table: str, schema: str | None = None) -> dict[str, Any]:
        """Obtiene estadísticas de una tabla.

        Args:
            table: nombre de la tabla.
            schema: esquema/owner (default: el usuario configurado).

        Returns:
            Dict con: row_count (exacto), total_size (legible; "N/D" si el
            usuario no puede ver los segmentos de otro esquema) y columns
            (lista de {"name", "type", "nullable"}).

        Ejemplo:
            >>> client.table_stats("ventas")
            {'row_count': 89123, 'total_size': '12.0 MB', 'columns': [...]}
        """
        table_u = _validate_identifier(table, "tabla")
        owner = _validate_identifier(schema or self.config.username, "esquema")
        qualified = f'"{owner}"."{table_u}"'
        columns_query = """
            SELECT column_name, data_type, nullable
            FROM all_tab_columns
            WHERE owner = :owner AND table_name = :table_name
            ORDER BY column_id
        """
        not_found = (
            f"La tabla {qualified} no existe o el usuario no tiene ningún "
            "privilegio sobre ella (falta GRANT SELECT)."
        )
        conn = self._connect()
        try:
            cur = conn.cursor()
            try:
                cur.execute(columns_query, owner=owner, table_name=table_u)
                columns = [
                    {"name": row[0], "type": row[1], "nullable": row[2] == "Y"}
                    for row in cur.fetchall()
                ]
                if not columns:
                    raise OracleDataError(not_found)

                cur.execute(f"SELECT COUNT(*) FROM {qualified}")
                row_count = cur.fetchone()[0]

                total_bytes = self._segment_bytes(cur, owner, table_u)
            except oracledb.Error as exc:
                raise _wrap_query_error(exc, not_found) from exc
            cur.close()
        finally:
            conn.close()
        return {
            "schema": owner,
            "table": table_u,
            "row_count": row_count,
            "total_size": _human_size(total_bytes),
            "columns": columns,
        }

    def _segment_bytes(self, cur, owner: str, table: str) -> int | None:
        """Intenta obtener el tamaño en bytes del segmento de la tabla.

        user_segments solo cubre el esquema propio; dba_segments requiere
        privilegios extra. Si ninguno es accesible se retorna None y el
        tamaño se reporta como "N/D".
        """
        if owner == self.config.username.upper():
            cur.execute(
                "SELECT SUM(bytes) FROM user_segments WHERE segment_name = :t",
                t=table,
            )
            row = cur.fetchone()
            return row[0] if row else None
        try:
            cur.execute(
                "SELECT SUM(bytes) FROM dba_segments "
                "WHERE owner = :o AND segment_name = :t",
                o=owner,
                t=table,
            )
            row = cur.fetchone()
            return row[0] if row else None
        except oracledb.Error:
            return None

    # ------------------------------------------------------------------ #
    # Capacidad 4: EXPLAIN PLAN de un query (NUNCA lo ejecuta)
    # ------------------------------------------------------------------ #

    def explain_query(self, query: str) -> dict[str, Any]:
        """Describe el plan de ejecución de un query SIN ejecutarlo.

        Usa EXPLAIN PLAN FOR: Oracle solo planifica el statement y escribe
        el plan en PLAN_TABLE (tabla temporal privada de la sesión); el
        query nunca se ejecuta ni modifica datos.

        Args:
            query: consulta SQL a analizar (solo se permite un statement,
                y debe ser un SELECT).

        Returns:
            Dict con: total_cost estimado, estimated_rows y el plan en
            texto legible (plan_text, formato DBMS_XPLAN).

        Ejemplo:
            >>> client.explain_query("SELECT * FROM ventas WHERE anio = 2026")
            {'total_cost': 154, 'estimated_rows': 8912, 'plan_text': '...'}
        """
        statement = query.strip().rstrip(";")
        if _has_multiple_statements(statement):
            raise OracleDataError(
                "Solo se permite analizar un statement a la vez (sin ';')."
            )
        if not statement.lower().lstrip().startswith("select"):
            raise OracleDataError(
                "explain_query solo acepta sentencias SELECT."
            )
        statement_id = uuid.uuid4().hex[:30]
        conn = self._connect()
        try:
            cur = conn.cursor()
            try:
                cur.execute(
                    f"EXPLAIN PLAN SET STATEMENT_ID = '{statement_id}' "
                    f"FOR {statement}"
                )
                cur.execute(
                    "SELECT cost, cardinality FROM plan_table "
                    "WHERE statement_id = :sid AND id = 0",
                    sid=statement_id,
                )
                row = cur.fetchone()
                total_cost, estimated_rows = (row or (None, None))

                cur.execute(
                    "SELECT plan_table_output FROM "
                    "TABLE(DBMS_XPLAN.DISPLAY('PLAN_TABLE', :sid))",
                    sid=statement_id,
                )
                plan_text = "\n".join(r[0] for r in cur.fetchall() if r[0])
            except oracledb.Error as exc:
                raise _wrap_query_error(
                    exc, f"Query inválido, no se pudo planificar: {exc}"
                ) from exc
            cur.close()
        finally:
            conn.close()
        return {
            "total_cost": total_cost,
            "estimated_rows": estimated_rows,
            "plan_text": plan_text,
        }
