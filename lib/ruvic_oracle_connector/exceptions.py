"""Excepciones propias del conector Oracle.

Separan los tres tipos de fallo que el usuario debe distinguir:
autenticación, red/servidor y datos. Nunca exponemos excepciones
crípticas del driver subyacente.
"""


class OracleConnectorError(Exception):
    """Error base del conector."""


class OracleAuthError(OracleConnectorError):
    """Credenciales inválidas o permisos insuficientes."""


class OracleNetworkError(OracleConnectorError):
    """No se pudo alcanzar el servidor (host/puerto/red/timeout)."""


class OracleDataError(OracleConnectorError):
    """La operación es válida pero el objeto no existe o el query es inválido."""
