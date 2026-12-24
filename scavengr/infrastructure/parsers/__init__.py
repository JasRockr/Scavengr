"""scavengr.infrastructure.parsers
====================================

Lectura de DBML: ``read_dbml`` y ``read_dbml_file`` al catálogo, ``DBMLParser``
(tolerante, al modelo de la 0.0.5) y ``dbml_syntax`` (gramática completa).
"""

from scavengr.infrastructure.parsers.dbml_parser import DBMLParser
from scavengr.infrastructure.parsers.dbml_reader import read_dbml, read_dbml_file

__all__ = [
    "DBMLParser",
    "read_dbml",
    "read_dbml_file",
]
