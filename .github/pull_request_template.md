## Qué cambia

<!-- Una o dos frases. Si corrige un hallazgo de la auditoría, cítalo: C2, A4, N12… -->

## Cómo se probó

<!-- Pruebas nuevas (primero fallan, después pasan), laboratorio, salida real de la CLI. -->

## Documentación

- [ ] Si cambia una limitación: README ("Estado del proyecto"), `index.html` (texto y `data-hallazgos`), avisos de `docs/guide/` y CHANGELOG con el ID entre paréntesis.
- [ ] Si cambia la salida de `extract` o del diccionario: `python scripts/capturas_pagina.py` con el laboratorio levantado (lo exige `tests/integration/lab/test_capturas_pagina.py`).
- [ ] Si cambia la salida de un comando: los ejemplos de `docs/guide/` y del README muestran la salida real.
- [ ] Si cambia un comando, una opción o una variable: la ayuda de la CLI, `docs/guide/` y el README.
- [ ] `mkdocs build --strict` pasa.
