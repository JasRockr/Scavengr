# DBML Formatter

Escribe el DBML directo del catálogo `scavengr.catalog/v1`. Las vistas y las tablas particionadas van como tablas con una nota, y los comentarios como notas; lo que DBML no puede representar va comentado y se avisa en `gaps`.

::: scavengr.infrastructure.formatters.dbml_formatter
    options:
      show_root_heading: true
      show_source: true
      heading_level: 2
