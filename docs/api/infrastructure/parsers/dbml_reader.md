# DBML Reader

Lee un DBML al catálogo `scavengr.catalog/v1`. Si el DBML trae el catálogo incrustado de Scavengr y no cambió, la lectura es exacta y no pasa por pydbml; si no, las tablas se leen con pydbml y lo que el DBML no dice o el catálogo no representa se avisa con el código `from_dbml`. La guía está en [Leer un DBML](../../../guide/catalog.md#leer-un-dbml).

::: scavengr.infrastructure.parsers.dbml_reader
    options:
      show_root_heading: true
      show_source: true
      heading_level: 2
