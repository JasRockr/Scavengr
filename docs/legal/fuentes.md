# Fuentes legales

Scavengr sugiere la sensibilidad de cada columna a partir de su nombre y el de su tabla, y le pone una categoría legal (en el diccionario, el campo `SENSIBILIDAD`; en la librería, `SensitivityAnalyzerService.analyze_sensitivity`). Esta página dice de dónde sale cada cita, con el texto literal consultado, la URL y la huella SHA-256 del documento descargado. Así puedes comprobar qué se leyó y cuándo.

!!! warning "Es una sugerencia, no un dictamen"
    La clasificación se basa en el nombre de la columna y el de su tabla: Scavengr no lee los datos. No reemplaza la revisión del responsable del tratamiento ni la de un abogado o del oficial de protección de datos.

Regla del proyecto: no se cita nada que no se haya leído en el texto oficial. Si algo no se puede verificar, se dice aquí y en la propia etiqueta.

## Cómo verificar una huella

Descarga el documento desde su URL y calcula su SHA-256:

```bash
# Linux y macOS
sha256sum documento.html
```

```powershell
# Windows PowerShell
Get-FileHash documento.html -Algorithm SHA256
```

Las páginas web cambian (menús, avisos, actualizaciones del emisor), así que la huella de una descarga posterior puede no coincidir aunque el artículo sea el mismo. En ese caso compara la cita literal de abajo con el texto vigente.

## Documentos consultados

Todos se consultaron el 13 de diciembre de 2026.

| Clave | Documento | Fuente | SHA-256 del archivo descargado |
| --- | --- | --- | --- |
| `ley1581` | Ley 1581 de 2012 (Colombia) | [Compilación normativa de Colpensiones](https://normativa.colpensiones.gov.co/colpens/compilacion/docs/ley_1581_2012.htm) | `f17604d4b5558ff4bd2c12f46a7204fee062bbf975091ef6f97fafd59c905f5f` |
| `ley1266` | Ley 1266 de 2008 (Colombia) | [Gestor Normativo de Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=34488) | `f7a2e633bd540a84c4e4562f19ef6d3298dc74231c5052d2cbb2b7516a2272ea` |
| `dec1377` | Decreto 1377 de 2013 (Colombia) | [Gestor Normativo de Función Pública (PDF)](https://www.funcionpublica.gov.co/eva/gestornormativo/norma_pdf.php?i=53646) | `f96024d4eb3b82430d3087ca764b565b91c0912ef07b6dd99b8d447ffb104bad` |
| `rgpd` | Reglamento (UE) 2016/679 (RGPD) | [EUR-Lex, versión en español](https://eur-lex.europa.eu/legal-content/ES/TXT/HTML/?uri=CELEX:32016R0679) | `30f797885c004c5c084de9a0d0f4abef01e52d1156fbe3092acbf6e2b7e2ef86` |
| `lopdgdd` | Ley Orgánica 3/2018 (LOPDGDD, España) | [BOE, texto consolidado](https://www.boe.es/buscar/act.php?id=BOE-A-2018-16673) | `a62b88314c8029f9d624a3978bbe1de137a9c0d682e9b4f4a3696816827b836e` |
| `pci-dss` | PCI DSS v4.0.1 (estándar de la industria de tarjetas de pago) | [PCI Security Standards Council (PDF)](https://docs-prv.pcisecuritystandards.org/PCI%20DSS/Standard/PCI-DSS-v4_0_1.pdf) | `4ed5e5bf2caf79f5c7cbe03fb6de61faf7bf708d92c43aa3cb3dee551dd7e00e` |

Las páginas de la Secretaría del Senado de Colombia no respondieron el día de la consulta. El PDF del Decreto 1377 lo genera el Gestor Normativo al pedirlo, así que cambia entre descargas: el autor del proyecto aportó otra copia (SHA-256 `d73fdcc9b2611ef9572239e76e1517a10c974e83043b804bf8290e06d09fcba4`) y el texto del art. 3 es idéntico en las dos. El BOE advierte que su texto consolidado "es de carácter informativo y no tiene valor jurídico".

## Citas

Cada cita tiene una clave; el resultado de `analyze_sensitivity` las lista en `fuentes`.

### Ley 1581 de 2012

`ley1581-art3c`: art. 3, lit. c.

> c) Dato personal: Cualquier información vinculada o que pueda asociarse a una o varias personas naturales determinadas o determinables;

`ley1581-art4b`: art. 4, lit. b.

> b) Principio de finalidad: El Tratamiento debe obedecer a una finalidad legítima de acuerdo con la Constitución y la Ley, la cual debe ser informada al Titular;

`ley1581-art4c`: art. 4, lit. c.

> c) Principio de libertad: El Tratamiento sólo puede ejercerse con el consentimiento, previo, expreso e informado del Titular. Los datos personales no podrán ser obtenidos o divulgados sin previa autorización, o en ausencia de mandato legal o judicial que releve el consentimiento;

`ley1581-art5`: art. 5.

> ARTÍCULO 5o. DATOS SENSIBLES. Para los propósitos de la presente ley, se entiende por datos sensibles aquellos que afectan la intimidad del Titular o cuyo uso indebido puede generar su discriminación, tales como aquellos que revelen el origen racial o étnico, la orientación política, las convicciones religiosas o filosóficas, la pertenencia a sindicatos, organizaciones sociales, de derechos humanos o que promueva intereses de cualquier partido político o que garanticen los derechos y garantías de partidos políticos de oposición así como los datos relativos a la salud, a la vida sexual y los datos biométricos.

`ley1581-art6`: art. 6, encabezado y lit. a.

> ARTÍCULO 6o. TRATAMIENTO DE DATOS SENSIBLES. Se prohíbe el Tratamiento de datos sensibles, excepto cuando: a) El Titular haya dado su autorización explícita a dicho Tratamiento, salvo en los casos que por ley no sea requerido el otorgamiento de dicha autorización;

La Ley 1581 no define "dato público", "dato semiprivado" ni "dato privado". En la compilación consultada esos términos solo aparecen en la jurisprudencia anotada, que señala que la ley no trae esas definiciones. Por eso Scavengr no atribuye esa clasificación a la Ley 1581, y menos a su art. 6, que trata del tratamiento de los datos sensibles.

### Ley 1266 de 2008

`ley1266-art3f`: art. 3, lit. f.

> f) Dato público. Es el dato calificado como tal según los mandatos de la ley o de la Constitución Política y todos aquellos que no sean semiprivados o privados, de conformidad con la presente ley. Son públicos, entre otros, los datos contenidos en documentos públicos, sentencias judiciales debidamente ejecutoriadas que no estén sometidos a reserva y los relativos al estado civil de las personas;

`ley1266-art3g`: art. 3, lit. g.

> g) Dato semiprivado. Es semiprivado el dato que no tiene naturaleza íntima, reservada, ni pública y cuyo conocimiento o divulgación puede interesar no sólo a su titular sino a cierto sector o grupo de personas o a la sociedad en general, como el dato financiero y crediticio de actividad comercial o de servicios a que se refiere el Título IV de la presente ley.

El art. 3, lit. h, define el dato privado:

> h) Dato privado. Es el dato que por su naturaleza íntima o reservada sólo es relevante para el titular.

### Decreto 1377 de 2013

`dec1377-art3n2`: art. 3, num. 2.

> 2. Dato público: Es el dato que no sea semiprivado, privado o sensible. Son considerados datos públicos, entre otros, los datos relativos al estado civil de las personas, a su profesión u oficio y a su calidad de comerciante o de servidor público. Por su naturaleza, los datos públicos pueden estar contenidos, entre otros, en registros públicos, documentos públicos, gacetas y boletines oficiales y sentencias judiciales debidamente ejecutoriadas que no estén sometidas a reserva.

### Reglamento (UE) 2016/679 (RGPD)

`rgpd-art4p1`: art. 4, punto 1.

> 1) «datos personales» : toda información sobre una persona física identificada o identificable («el interesado»); se considerará persona física identificable toda persona cuya identidad pueda determinarse, directa o indirectamente, en particular mediante un identificador, como por ejemplo un nombre, un número de identificación, datos de localización, un identificador en línea o uno o varios elementos propios de la identidad física, fisiológica, genética, psíquica, económica, cultural o social de dicha persona;

`rgpd-art9`: art. 9, apartado 1.

> 1. Quedan prohibidos el tratamiento de datos personales que revelen el origen étnico o racial, las opiniones políticas, las convicciones religiosas o filosóficas, o la afiliación sindical, y el tratamiento de datos genéticos, datos biométricos dirigidos a identificar de manera unívoca a una persona física, datos relativos a la salud o datos relativos a la vida sexual o las orientación sexuales de una persona física.

### Ley Orgánica 3/2018 (LOPDGDD, España)

`lopdgdd-art9`: art. 9, apartado 1.

> Artículo 9. Categorías especiales de datos. 1. A los efectos del artículo 9.2.a) del Reglamento (UE) 2016/679 , a fin de evitar situaciones discriminatorias, el solo consentimiento del afectado no bastará para levantar la prohibición del tratamiento de datos cuya finalidad principal sea identificar su ideología, afiliación sindical, religión, orientación sexual, creencias u origen racial o étnico. Lo dispuesto en el párrafo anterior no impedirá el tratamiento de dichos datos al amparo de los restantes supuestos contemplados en el artículo 9.2 del Reglamento (UE) 2016/679 , cuando así proceda.

La LOPD anterior (Ley Orgánica 15/1999) está derogada; por eso Scavengr no la cita:

> Disposición derogatoria única. Derogación normativa. 1. Sin perjuicio de lo previsto en la disposición adicional decimocuarta y en la disposición transitoria cuarta, queda derogada la Ley Orgánica 15/1999, de 13 de diciembre , de Protección de Datos de Carácter Personal.

### PCI DSS v4.0.1

El PCI Security Standards Council publica el estándar en inglés y pide aceptar una licencia para descargarlo; el autor del proyecto lo descargó así. Aquí van solo los extractos que cita Scavengr, en su idioma original y con su traducción. El PDF no se versiona.

`pci-req3`: requisito 3.

> Requirement 3: Protect Stored Account Data

(Requisito 3: proteger los datos de cuenta almacenados.)

`pci-3-3-1-2`: 3.3.1.2.

> 3.3.1.2 The card verification code is not stored upon completion of the authorization process.

(El código de verificación de la tarjeta no se guarda al completarse el proceso de autorización.)

`pci-3-4-1`: 3.4.1.

> 3.4.1 PAN is masked when displayed (the BIN and last four digits are the maximum number of digits to be displayed), such that only personnel with a legitimate business need can see more than the BIN and last four digits of the PAN.

(El PAN se enmascara al mostrarse: como máximo el BIN y los últimos cuatro dígitos, y solo el personal con una necesidad de negocio legítima puede ver más.)

`pci-3-5-1`: 3.5.1.

> 3.5.1 PAN is rendered unreadable anywhere it is stored by using any of the following approaches: • One-way hashes based on strong cryptography of the entire PAN. • Truncation (hashing cannot be used to replace the truncated segment of PAN). […] • Index tokens. • Strong cryptography with associated key-management processes and procedures.

(El PAN se hace ilegible dondequiera que se guarde, con alguno de estos métodos: hashes de una vía del PAN completo con criptografía fuerte, truncamiento, tokens de índice o criptografía fuerte con su gestión de claves.)

## Qué cita cada categoría

Las categorías, sus citas y sus términos viven en los paquetes de reglas que trae Scavengr (`scavengr/rules/packages/`, formato `scavengr.rules/v1`; ver [Reglas de clasificación](../guide/library.md#reglas-de-clasificacion)). El paquete `gdpr` suma a las categorías de `co-ley1581` las citas del RGPD y de la LOPDGDD; sin él quedan solo las colombianas.

| Nivel | Categoría | Paquete | Fuentes |
| --- | --- | --- | --- |
| CRÍTICO | Dato sensible (Ley 1581 de 2012, art. 5) | `co-ley1581` y `gdpr` | `ley1581-art5`, `ley1581-art6`, `ley1581-art4b`, `rgpd-art9`, `lopdgdd-art9` |
| CRÍTICO | Dato de tarjeta de pago (PCI DSS) | `pci` | `pci-req3`, `pci-3-3-1-2`, `pci-3-4-1`, `pci-3-5-1` |
| ALTO | Dato personal financiero | `co-ley1581` y `gdpr` | `ley1581-art3c`, `ley1581-art4c`, `ley1581-art4b`, `ley1266-art3g`, `rgpd-art4p1` |
| ALTO | Dato personal | `co-ley1581` y `gdpr` | `ley1581-art3c`, `ley1581-art4c`, `ley1581-art4b`, `rgpd-art4p1` |
| ALTO | Credencial de acceso | `base` | Ninguna: es una práctica de seguridad, no una norma |
| MEDIO | Dato personal indirecto | `co-ley1581` y `gdpr` | `ley1581-art3c`, `ley1581-art4b`, `rgpd-art4p1` |
| MEDIO | Dato público (estado civil, profesión u oficio) | `co-ley1581` y `gdpr` | `dec1377-art3n2`, `ley1266-art3f`, `rgpd-art4p1` |
| MEDIO | Dato comercial reservado | `base` | Ninguna: depende de la política de la organización |
| BAJO | Sin indicios de dato personal en el nombre | `base` | Ninguna |

La auditoría técnica recomienda que un abogado o el oficial de protección de datos revise estas reglas antes de la versión 1.0.
