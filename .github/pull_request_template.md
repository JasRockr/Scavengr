## Qué cambia

<!-- Una o dos frases. Si corrige un hallazgo de la auditoría, cítalo: C2, A4, N12… -->

## Cómo se probó

<!-- Pruebas nuevas (primero fallan, después pasan), laboratorio, salida real de la CLI. -->

## Documentación

- [ ] Si cambia una limitación: README ("Estado del proyecto"), `index.html` (texto y `data-hallazgos`), avisos de `docs/guide/` y CHANGELOG con el ID entre paréntesis.
- [ ] Si cambia la salida de `extract`, del diccionario, de la bienvenida o del instalador: `python scripts/capturas_pagina.py --instalador` con el laboratorio levantado (lo exige `tests/integration/lab/test_capturas_pagina.py`).
- [ ] Si cambia la salida de un comando: los ejemplos de `docs/guide/` y del README muestran la salida real.
- [ ] Si cambia un comando, una opción o una variable: la ayuda de la CLI, `docs/guide/`, el README y, si es una variable, la plantilla de `init` (`scavengr/config/env_template.py` y `.env.example`).
- [ ] Si cambia un docstring con ejemplo: `tests/unit/test_docstrings_ejemplos.py` lo ejecuta.
- [ ] `mkdocs build --strict` pasa.
