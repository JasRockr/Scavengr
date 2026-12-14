# Scavengr

> _"Descubre lo que tus bases esconden."_

Scavengr es una herramienta de línea de comandos que lee los metadatos de una base de datos (PostgreSQL, MySQL/MariaDB o SQL Server) y genera un archivo DBML, un diccionario de datos con la sensibilidad de cada columna y un informe de calidad del esquema.

```bash
curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh   # Windows: irm https://scavengr.jsonrivera.dev/install.ps1 | iex
scavengr init
scavengr extract -o esquema.dbml
scavengr validate -i esquema.dbml
scavengr dictionary -i esquema.dbml -o diccionario.xlsx
scavengr report -i esquema.dbml -o informe.xlsx
scavengr info      # versión, drivers instalados y entorno
```

!!! warning "Proyecto en alfa"
    En octubre de 2026 una auditoría técnica encontró fallos que daban resultados incorrectos sin avisar. La 0.0.5 los corrige, cada uno con una prueba contra bases reales. Sigue abierto: la clasificación de sensibilidad se basa solo en el nombre de la columna y en un catálogo fijo (C5); las reglas configurables llegan en la Fase 1. El estado está en el [README](https://github.com/JasRockr/Scavengr#estado-del-proyecto) y el detalle en la [auditoría](https://github.com/JasRockr/Scavengr/blob/main/docs/auditoria-tecnica/README.md). El sitio del proyecto es [scavengr.jsonrivera.dev](https://scavengr.jsonrivera.dev/).

## Guías

- [Instalación](guide/installation.md): el instalador y, como alternativas, pipx, uv, pip y el código
- [Primeros pasos](guide/quickstart.md): de la instalación al informe, con la salida de cada comando y cómo probarlo contra el laboratorio
- [Configuración](guide/configuration.md)
- [Comandos](guide/commands.md)
- [Referencia de la API](api/core/entities.md), generada desde los docstrings
- [Cómo contribuir](contributing.md)

## Arquitectura

```mermaid
graph TD
    CLI[cli.py] --> APP[application: casos de uso]
    APP --> CORE[core: entidades y servicios]
    APP --> INFRA[infrastructure]
    INFRA --> DB[conectores y escáneres]
    INFRA --> DBML[parser y formateador DBML]
    INFRA --> OUT[exportadores y caché]
```

- **core:** entidades del esquema, interfaces y servicios (clasificación de sensibilidad, descripciones, máscaras, ejemplos).
- **application:** un caso de uso por comando (`extract`, `validate`, `dictionary`, `report`), cada uno devuelve un resultado en vez de imprimir.
- **infrastructure:** conexión y lectura de cada motor, caché de metadatos, parser y formateador DBML y escritura de Excel, CSV y JSON.
- **cli.py:** la línea de comandos.

## Licencia

MIT. Ver [LICENSE](https://github.com/JasRockr/Scavengr/blob/main/LICENSE).
