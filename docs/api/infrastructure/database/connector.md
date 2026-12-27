# Database Connector

La base que reciben los escáneres, con la barrera que comparten todas sus consultas: solo `SELECT`. Es interna de la [fuente de SQLAlchemy](../source.md); para extraer, usa `sg.scan`. Los conectores de cada motor, `create_connector` y `ConnectionManager` de la 0.0.5 se quitaron en la 0.5.0.

::: scavengr.infrastructure.database.connector
    options:
      show_root_heading: true
      show_source: true
      heading_level: 2
