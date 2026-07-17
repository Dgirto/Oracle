"""Conector Ruvic de solo lectura para Oracle Database."""

from .client import OracleClient
from .config import ENV_PREFIX, OracleConfig
from .exceptions import (
    OracleAuthError,
    OracleConnectorError,
    OracleDataError,
    OracleNetworkError,
)
from .logging_utils import setup_logging

__all__ = [
    "ENV_PREFIX",
    "OracleAuthError",
    "OracleClient",
    "OracleConfig",
    "OracleConnectorError",
    "OracleDataError",
    "OracleNetworkError",
    "setup_logging",
]

__version__ = "1.0.0"
