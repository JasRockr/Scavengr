"""La fuente con SQLAlchemy Inspector: de la configuración al catálogo
``scavengr.catalog/v2``.

>>> from scavengr.infrastructure.source import create_engine_from_config, scan
>>> engine = create_engine_from_config(config)  # doctest: +SKIP
>>> result = scan(engine)  # doctest: +SKIP
>>> result.catalog.source.engine  # doctest: +SKIP
'postgresql'
"""

from scavengr.infrastructure.source.engine import (
    build_url,
    config_from_url,
    create_engine_from_config,
)
from scavengr.infrastructure.source.inspector import ScanResult, scan

__all__ = [
    "ScanResult",
    "build_url",
    "config_from_url",
    "create_engine_from_config",
    "scan",
]
