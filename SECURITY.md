# Política de seguridad

Scavengr se conecta a tus bases de datos con tus credenciales para leer su estructura. Por eso, cualquier fallo que pueda exponer esas credenciales, escribir en una base o ejecutar código en tu equipo se trata antes que cualquier otro trabajo.

## Versiones con soporte

Solo la última versión publicada en [PyPI](https://pypi.org/project/scavengr/) recibe correcciones de seguridad.

| Versión | Correcciones de seguridad |
| --- | --- |
| 0.5.0 y posteriores | Sí, la última publicada |
| 0.0.5 | No. Actualiza a la 0.5.0 |
| 0.0.4.post1 y anteriores | No. Actualiza: la 0.0.4.post1 fija `python-dotenv==1.1`, afectada por PYSEC-2026-2270 |

## Cómo reportar una vulnerabilidad

No abras un issue público: lo vería cualquiera antes de que haya una corrección.

1. **Recomendado:** el formulario privado de GitHub, en [Report a vulnerability](https://github.com/JasRockr/Scavengr/security/advisories/new). Solo lo ves tú y el mantenedor.
2. **Por correo:** jsonrivera@proton.me, con el asunto `[Scavengr] Seguridad`.

Incluye, si puedes:

- La versión y el entorno: la salida de `scavengr info` sirve (no muestra contraseñas ni el contenido de tus `.env`).
- El motor de base de datos y su versión.
- Los pasos para reproducirlo y qué impacto tiene.
- Una prueba de concepto, mejor contra el [laboratorio](https://scavengr.jsonrivera.dev/docs/guide/quickstart/#probar-sin-una-base-propia-el-laboratorio) del repositorio.

Nunca envíes credenciales reales ni datos de tus bases.

## Qué esperar

Scavengr lo mantiene una persona en su tiempo libre. Estos plazos son los que se pueden cumplir:

| Paso | Plazo |
| --- | --- |
| Acuse de recibo | 7 días |
| Evaluación inicial: si se confirma y con qué gravedad | 14 días |
| Corrección de una vulnerabilidad crítica o alta | Objetivo de 30 días; tiene prioridad sobre cualquier otro trabajo |
| Corrección de una vulnerabilidad media o baja | En la siguiente versión |

Si la corrección va a tardar, se publica antes una mitigación. Si en 14 días no recibiste el acuse, escribe al correo como segunda vía: puede que el primer mensaje no haya llegado.

## Divulgación coordinada

- La vulnerabilidad se publica cuando hay corrección, o a los 90 días del reporte si no la hay todavía, lo que ocurra primero. El plazo se puede ampliar de común acuerdo.
- Se publica como aviso de seguridad en GitHub, con CVE cuando corresponda, y en el [CHANGELOG](https://github.com/JasRockr/Scavengr/blob/main/CHANGELOG.md).
- Quien la reporta aparece en el aviso, si lo desea.

## Alcance

Entran:

- El paquete `scavengr`: la librería y la CLI.
- Los instaladores `install.sh` e `install.ps1` y su publicación en el sitio.
- El sitio [scavengr.jsonrivera.dev](https://scavengr.jsonrivera.dev/).

Algunos ejemplos de lo que interesa: ejecución de código al leer un DBML o un `.env`, inyección en las consultas o en la cadena de conexión, credenciales o valores de las tablas en los logs, la caché o las salidas, una escritura en la base pese a la sesión de solo lectura, o un instalador que cambie algo que su plan no mostró.

No entran, y conviene reportarlas a su proyecto: las vulnerabilidades de los drivers (psycopg2, mysql-connector-python, pyodbc), de los motores de base de datos o de uv y pipx. Si afectan a cómo Scavengr los usa, sí repórtalas aquí. Tampoco las configuraciones del propio usuario, como un `.env` con credenciales dentro de un repositorio público.

## Qué hace Scavengr con tus datos

- Lee solo la estructura de la base (el catálogo: tablas, columnas, llaves e índices), nunca el contenido de las tablas.
- Abre la sesión en solo lectura en PostgreSQL y MySQL/MariaDB. SQL Server no tiene ese modo: si el usuario puede escribir, `extract` lo avisa en un recuadro de seguridad.
- Las contraseñas nunca van a los logs ni a la caché. La caché guarda solo la estructura y, en Linux y macOS, solo la puede leer tu usuario.
- No envía datos a ningún servicio. El instalador solo consulta en PyPI la versión publicada.
- Trata como no confiable lo que lee y lo que copia de la base o de un DBML, porque alguien más lo puede haber escrito: lee cada archivo hasta un límite (DBML 32 MiB, `.env` 1 MiB, caché 64 MiB) y descomprime el catálogo incrustado de un DBML con un tope proporcional al archivo; en Excel ninguna celda se guarda como fórmula y en CSV las que empiezan con `=`, `+`, `-`, `@`, tabulador o retorno llevan un apóstrofo; y la consola muestra escritos los caracteres de control, sin enviarlos a la terminal. Cada cambio se avisa.
