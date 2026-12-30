"""Escribe el JSON Schema publicado de ``scavengr.catalog/v2``.

``schemas/catalog/v2.json`` se publica en el sitio y una prueba exige que sea igual al
que genera el modelo. Si cambias el modelo, corre este script y revisa el diff: v2 solo
admite campos opcionales o códigos nuevos; cualquier otro cambio exige v3. ``v1.json``
se conserva tal cual: es el contrato que lee la 0.5.

Uso::

    python scripts/esquema_catalogo.py
"""

import json
from pathlib import Path

from scavengr.catalog import json_schema

DESTINO = Path(__file__).resolve().parents[1] / "schemas" / "catalog" / "v2.json"


def main() -> None:
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(
        json.dumps(json_schema(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Escrito {DESTINO}")


if __name__ == "__main__":
    main()
