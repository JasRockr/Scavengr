# Benchmark de clasificación de sensibilidad

Mide qué tan bien Scavengr sugiere el nivel de sensibilidad de una columna. Es la base de la puerta de la Fase 2: recall ≥ 90 % sobre el conjunto de prueba y precisión ≥ 85 % en ALTO y en CRÍTICO, medidos en CI.

| Archivo | Qué es |
| --- | --- |
| `conceptos.py` | La fuente: cada concepto (un tipo de contenido de columna) con su categoría y las formas en que aparece su nombre |
| `generar.py` | Escribe `clasificacion.csv` desde los conceptos, determinista por semilla |
| `clasificacion.csv` | El benchmark: una fila por columna, con su etiqueta. Se versiona para revisarlo en cada PR |
| `metricas.py` | Mide un clasificador contra el CSV |
| `auditoria.csv` | Los 65 nombres del benchmark de la auditoría (C5); todos siguen dentro de `clasificacion.csv` |

```bash
python -m tests.benchmark.generar            # regenera el CSV tras cambiar conceptos.py
python -m tests.benchmark.generar --check    # comprueba que el CSV está al día
python -m tests.benchmark.metricas           # recall, precisión y falsos positivos
python -m tests.benchmark.metricas --fallos dev
```

Todo es sintético: ningún nombre de columna, tabla o esquema sale de una base real (regla de la auditoría).

## Protocolo de etiquetado

### Qué se etiqueta

Cada fila es una columna: tabla, nombre y tipo de dato. La etiqueta es el nivel de lo que esa columna **contiene** en una base realista, no lo que el clasificador hace hoy. Si el vocabulario actual no conoce un nombre, la fila igual lleva su nivel real; eso es justo lo que el benchmark mide.

Cuando el nombre solo no basta y la tabla lo aclara (`nombre` en `productos` no es de una persona), la fila lleva `context=tabla`. Un clasificador que solo mira el nombre de la columna no puede acertarlas; se cuentan igual, porque en un diccionario real aparecen.

### Niveles

| Nivel | Categorías | Qué contiene | Fundamento |
| --- | --- | --- | --- |
| CRÍTICO | `sensible` | Datos que afectan la intimidad o pueden generar discriminación: salud (diagnósticos, medicamentos, afiliación a salud, embarazo, VIH, vacunas), biométricos y genéticos, origen racial o étnico, orientación política, convicciones religiosas, afiliación sindical, vida sexual, identidad de género, condición de víctima | Ley 1581 de 2012, art. 5; RGPD art. 9 |
| CRÍTICO | `pago` | Datos del titular de una tarjeta y de autenticación: número (PAN), CVV, vencimiento, nombre del titular, PIN, banda magnética | PCI DSS v4.0.1, requisito 3 |
| ALTO | `personal` | Datos que identifican a una persona natural: documento de identidad, nombres y apellidos, contacto (correo, teléfono, dirección), fecha de nacimiento, foto, firma, familiares, antecedentes | Ley 1581 de 2012, art. 3, lit. c; RGPD art. 4, punto 1 |
| ALTO | `credencial` | Lo que abre un acceso: contraseñas y sus hashes, tokens, llaves de API, secretos OTP, PIN de usuario, respuestas de seguridad | No es dato personal: protege el acceso |
| ALTO | `financiero` | Datos financieros y crediticios de una persona: salario, ingresos, cuentas, saldos, deudas, mora, historial crediticio, embargos | Ley 1581 de 2012, art. 3, lit. c; Ley 1266 de 2008, art. 3, lit. g (dato semiprivado) |
| MEDIO | `indirecto` | Datos que, juntos, identifican: edad, sexo, género, tipo de documento, nacionalidad, IP, MAC, dispositivo, ubicación, placa, cargo, usuario, escolaridad, estrato, ciudad o código postal de residencia | Ley 1581 de 2012, art. 3, lit. c (información que pueda asociarse a una persona); RGPD art. 4, punto 1 |
| MEDIO | `publico` | Datos públicos de una persona: estado civil, profesión u oficio | Decreto 1377 de 2013, art. 3, num. 2 |
| MEDIO | `comercial` | Información reservada del negocio: costos, márgenes, condiciones comerciales | No es dato personal |
| BAJO | `ninguna` | Nada de lo anterior: claves técnicas, fechas de registro, estados, cantidades, valores, códigos, datos de sistema, y datos de personas jurídicas | El dato personal es el de personas naturales (Ley 1581 de 2012, art. 3, lit. c) |

Las citas son las del clasificador, verificadas en [Fuentes legales](../../docs/legal/fuentes.md). La Ley 1581 no define "público, semiprivado, privado"; esas clases son de la Ley 1266 y no se atribuyen al art. 6. El nivel es una sugerencia técnica: no reemplaza la revisión del responsable del tratamiento.

### Casos difíciles

- **Una palabra sensible que no es de una persona.** `diagnostico_falla` en un taller, `huella_carbono`, `raza` en `mascotas`, `genero_musical`, `clave_producto`, `tokens_usados` de un modelo de lenguaje, `cargo_envio`, `eps_trimestral` (utilidad por acción), `documento_soporte` contable, `numero_cuenta_contable`: BAJO.
- **"Tarjeta" que no es de pago.** `tarjeta_identidad` y `tarjeta_profesional` identifican a una persona: ALTO, no CRÍTICO.
- **Persona jurídica.** El NIT, el nombre, el teléfono y la dirección de una empresa o una sede: BAJO. El NIT en `clientes` puede ser de una persona natural: ALTO.
- **Correo de trabajo.** Suele llevar el nombre (`nombre.apellido@empresa`): ALTO. El teléfono de oficina y la extensión: MEDIO.
- **Agregados.** `edad_promedio` de un reporte describe a muchas personas: BAJO.
- **Claves técnicas.** `id_cliente` o `uuid` no son el dato; el dato está en la tabla a la que apuntan: BAJO.
- **Ambiguos sin salida.** Si ni la tabla ni el nombre permiten decidir (`observaciones` de texto libre, `cc` que puede ser cédula o centro de costo), el concepto no entra al benchmark.

### Formas y estilos

Cada concepto trae las formas con que aparece su nombre, en español y en inglés, con abreviaturas (`nro`, `num`, `fec`, `tel`, `cel`, `dir`, `dx`, `hc`). `generar.py` escribe cada forma en snake_case y, la mitad de las veces, también en otro estilo al azar entre camelCase, PascalCase, MAYÚSCULAS, con el prefijo de la tabla (`cli_`, `usr_`), con las palabras juntas (`fechanacimiento`) o con tildes (`dirección`). La tabla sale de las de su familia (personas, salud, pagos, sistema…), salvo que la forma la fije con `tabla:forma`.

### Desarrollo y prueba

Los conceptos se reparten 70/30 entre desarrollo (`dev`) y prueba (`test`) dentro de cada nivel y contexto, por la huella SHA-256 de su id y la semilla. Todas las filas de un concepto quedan del mismo lado, para que las variantes de un nombre visto en desarrollo no inflen la prueba.

Al escribir reglas o ajustar el vocabulario se miran solo los fallos de `dev`. El conjunto `test` mide la generalización y es el que cuenta para la puerta.

### Cómo se mide

- **Recall:** de las columnas con nivel real MEDIO o más, cuántas reciben su nivel real o uno mayor.
- **Precisión en ALTO y en CRÍTICO:** de las columnas que el clasificador pone en ese nivel, cuántas tienen ese nivel real o uno mayor. Poner en ALTO algo CRÍTICO cuenta contra el recall, no contra la precisión.
- **Falsos positivos:** de las columnas BAJO, cuántas reciben MEDIO o más.

### Cambiar el benchmark

Un concepto nuevo o una etiqueta cambiada va en `conceptos.py`, con la razón en el PR, y se regenera el CSV. Una prueba exige que el CSV esté al día, que no haya dos etiquetas para la misma columna y que sigan los 65 nombres de la auditoría con su nivel. El trinquete de `tests/unit/test_clasificador_benchmark.py` solo deja subir las métricas; si un cambio de etiquetas las baja, el PR ajusta el trinquete y explica por qué.
