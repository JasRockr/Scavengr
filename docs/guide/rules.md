# Reglas de clasificación

La sensibilidad de cada columna sale de reglas en YAML, en el formato `scavengr.rules/v1`. Scavengr trae cuatro paquetes y les puedes sumar los tuyos: términos de tu dominio, categorías propias o términos que en tu base no son sensibles. Cómo se decide cada columna está en [Comandos](commands.md#dictionary).

| Paquete incluido | Qué trae |
| --- | --- |
| `base` | Credenciales de acceso, información comercial reservada, la categoría por defecto, las abreviaturas, las palabras que indican que una columna no describe a una persona y las tablas que describen personas y las que no |
| `co-ley1581` | Datos sensibles, personales, financieros, indirectos y públicos según la Ley 1581 de 2012, la Ley 1266 de 2008 y el Decreto 1377 de 2013 |
| `pci` | Datos de tarjetas de pago (PCI DSS v4.0.1) |
| `gdpr` | No crea categorías: suma a las de `co-ley1581` las citas del RGPD y de la LOPDGDD |

Las citas de cada categoría y sus fuentes están en [Fuentes legales](../legal/fuentes.md). La clasificación es una sugerencia: no reemplaza la revisión del responsable del tratamiento.

## Reglas propias

Un archivo de reglas propio se carga después de los incluidos. Puede sumar categorías, términos, abreviaturas, palabras de contexto y tablas, y quitar términos incluidos. Por ejemplo, `mi-empresa.yaml`:

```yaml
schema: scavengr.rules/v1
package: mi-empresa
description: Reglas de Mi Empresa
extends:
  personal:
    # En Mi Empresa, el código de cliente identifica a la persona
    terms: [cliente codigo]
  financiero:
    # «saldo» es el saldo de puntos de fidelidad, no un dato financiero
    remove_terms: [saldo]
```

Con el laboratorio de PostgreSQL, `dictionary` dice qué reglas usó:

```text
$ scavengr dictionary -i esquema.json -o diccionario.xlsx --rules mi-empresa.yaml
Reglas: base, co-ley1581, pci, gdpr, mi-empresa
Diccionario generado: diccionario.xlsx (38 entradas, EXCEL, 11,179 bytes)
```

Y la explicación de cada columna dice qué paquete decidió y qué se quitó:

```python
from scavengr.core.services import SensitivityAnalyzerService
from scavengr.rules import load_rules

svc = SensitivityAnalyzerService(rules=load_rules(["mi-empresa.yaml"]))
for tabla, columna in [("rrhh.empleados", "cliente_codigo"), ("public.clientes", "saldo")]:
    c = svc.classify(columna, tabla)
    print(f"{tabla}.{columna}: {c.level} ({c.confidence_label})")
    print(f"  {c.explanation}")
```

```text
rrhh.empleados.cliente_codigo: ALTO (alta)
  Coincide con «cliente codigo» (Dato personal (Ley 1581 de 2012, art. 3, lit. c), paquete mi-empresa).
public.clientes.saldo: BAJO (media)
  Ningún término de las reglas coincide con el nombre. «saldo» no cuenta: el paquete mi-empresa lo quitó de «financiero».
```

## Cómo se pasan

| Dónde | Cómo |
| --- | --- |
| CLI | `--rules ARCHIVO` en `extract`, `dictionary` y `report`; se puede repetir para varios archivos |
| `.env` | `SCAVENGR_RULES=reglas/mi-empresa.yaml,reglas/rrhh.yaml`, separados por comas; vale para los tres comandos |
| Python | `rules=` en `sg.scan`, `sg.dictionary` y `sg.report`: un archivo, una lista de archivos o un `RuleSet` de `scavengr.rules.load_rules` |

`--rules` reemplaza a `SCAVENGR_RULES`. Los archivos se cargan en el orden dado, después de los incluidos. Las rutas aceptan variables de entorno y `~`, como `-i` y `-o`. `extract` clasifica el catálogo con las mismas reglas: la clasificación de cada columna va en `classification`, con el paquete de su categoría (ver [Catálogo](catalog.md#forma)).

## Formato

Un archivo de reglas es un mapa YAML. Las claves que no están aquí son un error.

| Clave | Qué es |
| --- | --- |
| `schema` | Siempre `scavengr.rules/v1` |
| `package` | Nombre del paquete: minúsculas, dígitos, `-` y `_` (`mi-empresa`) |
| `description` | Texto libre, opcional |
| `categories` | Categorías nuevas, por su clave (`secreto_industrial`) |
| `extends` | Lo que sumas o quitas a una categoría que ya existe (`personal`, `credencial`…) |
| `abbreviations` | Abreviatura → palabras (`lgj: legajo`): se expanden antes de buscar los términos |
| `non_personal_context` | Palabras que, en el nombre de una columna, dicen que no describe a una persona (`producto`) |
| `non_personal_tables`, `person_tables` | Palabras de tablas que no describen personas (`sucursal`) y que sí (`cliente`) |
| `documents`, `sources` | Documentos legales y citas, como en los paquetes incluidos |
| `default_category` | La categoría de lo que no coincide; la fija `base` y solo un paquete puede hacerlo |

Una categoría nueva:

```yaml
categories:
  secreto_industrial:
    level: ALTO            # CRÍTICO, ALTO, MEDIO o BAJO
    priority: 10           # 0 a 1000: a igual nivel, gana la mayor (opcional)
    about_person: false    # si es de una persona; una tabla que no las describe la anula (por defecto, true)
    label: Secreto industrial
    regulation: Política interna de confidencialidad
    retention: Según la política de la organización.
    observations: Restringe el acceso por necesidad de negocio.
    sources: []            # citas de `sources` (opcional)
    terms: [formula receta, receta maestra]
    patterns: []           # expresiones regulares (opcional; ver abajo)
```

En `extends.<categoría>` caben `terms`, `patterns`, `remove_terms`, `regulation` (se suma a la de la categoría, después de un `;`) y `sources`.

Un término es una secuencia de palabras en minúsculas, sin tildes, separadas por un espacio (hasta ocho), como las produce el tokenizador: `numero documento` coincide con `NumeroDocumento`, `numero_documento` y `nro_doc`. Un término con tilde, con mayúsculas o con una abreviatura nunca coincidiría, así que es un error, como lo es un término que ya está en otra categoría. Si dos términos se solapan en un nombre, manda el más largo: por eso `palabra clave`, en la categoría por defecto, gana a `clave`. `remove_terms` quita términos de una categoría; quitar uno que no está es un error.

## Expresiones regulares

`patterns` acepta expresiones regulares para lo que un término no alcanza, como `^cod_emp_\d+$`. Se buscan en el nombre partido en palabras y unido con `_` (`CodEmp123` → `cod_emp_123`), y su coincidencia cubre el nombre entero.

Corren solo con [google-re2](https://pypi.org/project/google-re2/), que garantiza tiempo lineal: ningún patrón puede trabar la clasificación (ReDoS). Nunca se usa `re` de Python. Por eso RE2 no admite retrorreferencias (`\1`) ni lookarounds (`(?=…)`), y un patrón con ellos es un error. Se instala aparte:

```bash
pip install "scavengr[re2]"            # con pip
pipx inject scavengr google-re2        # si instalaste con el instalador o con pipx
uv tool install "scavengr[postgres,re2]" --force   # con uv
```

Sin RE2, un archivo con `patterns` da un error que dice cómo instalarlo; las reglas sin patrones no lo necesitan.

## Seguridad y límites

Un archivo de reglas se lee como entrada ajena, aunque sea tuyo, porque puede venir de otra persona:

- Hasta 1 MiB (`MAX_RULES_BYTES`; `read_rules_file(ruta, max_bytes=...)` acepta otro límite).
- `yaml.safe_load`, sin alias ni anclas (`&`, `*`: una "bomba" de YAML los usa para multiplicar el trabajo), sin fusiones (`<<`), sin claves repetidas y sin etiquetas de Python (`!!python/...`).
- Un modelo estricto: tipos exactos, claves conocidas y textos acotados.
- Como mucho 100 patrones por paquete, de hasta 200 caracteres cada uno, evaluados con RE2 en una sola pasada por nombre.

Un error dice el archivo y la línea, y el comando termina sin escribir nada:

```text
$ scavengr dictionary -i esquema.json -o d.xlsx --rules mal.yaml
Error: mal.yaml: no cumple scavengr.rules/v1: categories.secreto_industrial.level (línea 5): Input should be 'CRÍTICO', 'ALTO', 'MEDIO' or 'BAJO'
```
