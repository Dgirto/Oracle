"""Prueba de conexión estándar del conector oracle.

Firma estándar Ruvic: def test_connection() -> tuple[bool, str]
- Lee la configuración EXCLUSIVAMENTE de las env vars RUVIC_ORACLE_*.
- Nunca lanza excepciones; retorna (ok, mensaje).

Ejecutable también como script para pruebas locales:
    python test_connection.py
"""

from __future__ import annotations


def test_connection() -> tuple[bool, str]:
    """Conecta a Oracle y ejecuta SELECT 1 FROM DUAL usando las env vars RUVIC_ORACLE_*."""
    try:
        from ruvic_oracle_connector import (
            OracleAuthError,
            OracleClient,
            OracleDataError,
            OracleNetworkError,
        )
    except ImportError:
        return (
            False,
            (
                "La librería ruvic-oracle-connector no está instalada. "
                "Instala con: pip install git+https://github.com/Dgirto/"
                "Oracle.git#subdirectory=lib"
            ),
        )

    try:
        client = OracleClient()  # valida que existan las env vars
    except ValueError as exc:
        return False, str(exc)

    try:
        client.ping()
    except OracleAuthError as exc:
        return False, f"Autenticación fallida: {exc}"
    except OracleNetworkError as exc:
        return False, f"Error de red: {exc}"
    except OracleDataError as exc:
        return False, f"Error de datos: {exc}"
    except Exception as exc:  # noqa: BLE001 - red de seguridad: jamás propagar
        return False, f"Error inesperado: {exc}"

    return (
        True,
        (
            f"Conexión exitosa a {client.config.host}:{client.config.port}/"
            f"{client.config.service_name}"
        ),
    )


if __name__ == "__main__":
    ok, message = test_connection()
    print(f"{'OK' if ok else 'FALLO'}: {message}")
    raise SystemExit(0 if ok else 1)
