# Scavengr

> _"Descubre lo que tus bases esconden."_

Scavengr es una herramienta de línea de comandos que lee los metadatos de una base de datos (PostgreSQL, MySQL/MariaDB o SQL Server) y genera un archivo DBML, un diccionario de datos con la sensibilidad de cada columna y un informe de calidad del esquema. También se usa desde Python: `import scavengr as sg` hace lo mismo, una función por paso.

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
    En octubre de 2026 una auditoría técnica encontró fallos que daban resultados incorrectos sin avisar. La versión actual, la 0.5.0, los corrige, cada uno con una prueba contra bases reales, y suma el catálogo `scavengr.catalog/v1` y el uso desde Python (`import scavengr as sg`). Sigue abierto: la clasificación de sensibilidad se decide por los nombres, sin leer los datos, con un vocabulario fijo (C5); las reglas configurables, la confianza y explicación de cada clasificación y el muestreo opcional de valores llegan en la 0.6.0, con la Fase 2, ya en curso. El estado está en el [README](https://github.com/JasRockr/Scavengr#estado-del-proyecto) y el detalle en la [auditoría](https://github.com/JasRockr/Scavengr/blob/main/docs/auditoria-tecnica/README.md). El sitio del proyecto es [scavengr.jsonrivera.dev](https://scavengr.jsonrivera.dev/).

## Guías

- [Instalación](guide/installation.md): el instalador y, como alternativas, pipx, uv, pip y el código
- [Primeros pasos](guide/quickstart.md): de la instalación al informe, con la salida de cada comando y cómo probarlo contra el laboratorio
- [Configuración](guide/configuration.md)
- [Comandos](guide/commands.md)
- [Usar Scavengr desde Python](guide/library.md): la fachada `sg.*`, con un ejemplo completo
- [Referencia de la API](api/fachada.md), generada desde los docstrings
- [Cómo contribuir](contributing.md)

## Arquitectura

```text
cli.py · api.py (sg.*)
  └─ application: casos de uso
       ├─ core: entidades y servicios
       └─ infrastructure
            ├─ fuente: SQLAlchemy Inspector
            ├─ parser y formateador DBML
            └─ exportadores y caché
```

<!--
Respaldo del diagrama en Mermaid. Sigue configurado en mkdocs.yml, pero en la portada va
en texto: con un bloque mermaid, Material lo descarga desde unpkg.com y le pasa la IP de
quien visita a un tercero (ver DEPLOYMENT.md).

```mermaid
graph TD
    CLI[cli.py] --> APP[application: casos de uso]
    APP --> CORE[core: entidades y servicios]
    APP --> INFRA[infrastructure]
    INFRA --> DB[fuente: SQLAlchemy Inspector]
    INFRA --> DBML[parser y formateador DBML]
    INFRA --> OUT[exportadores y caché]
```
-->

- **core:** entidades del esquema y servicios (clasificación de sensibilidad, descripciones, máscaras, ejemplos), y el paso del catálogo a esas entidades.
- **application:** un caso de uso por comando (`extract`, `validate`, `dictionary`, `report`), cada uno devuelve un resultado en vez de imprimir.
- **infrastructure:** lectura de cada motor con SQLAlchemy Inspector (en solo lectura), caché de metadatos, parser y formateador DBML y escritura de Excel, CSV y JSON.
- **cli.py** y **api.py:** la línea de comandos y la fachada `import scavengr as sg`, que usan los mismos casos de uso.

??? note "Privacidad de esta documentación"
    Para mostrar la versión y las estrellas del repositorio, esta documentación consulta la API pública de GitHub desde tu navegador, así que GitHub recibe tu IP. Es la única petición a un tercero del sitio: la [página de inicio](https://scavengr.jsonrivera.dev/) no hace ninguna.

## Licencia

Apache-2.0 desde la 0.0.5. Ver [LICENSE](https://github.com/JasRockr/Scavengr/blob/main/LICENSE) y [NOTICE](https://github.com/JasRockr/Scavengr/blob/main/NOTICE). Las versiones publicadas hasta la 0.0.4.post1 se distribuyeron bajo la licencia MIT y la conservan.
