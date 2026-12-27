"""Usos que ``mypy --strict`` debe rechazar: un nombre que no existe y uno de la 0.0.5.

No se ejecuta: ``tests/unit/test_api_tipada.py`` comprueba que mypy marca cada línea
con ``# error`` (hallazgo 1 de ``gate-reviewer``: el ``__getattr__`` del paquete hacía
``Any`` cualquier atributo).
"""

import scavengr as sg

sg.no_existe  # error  # noqa: B018
sg.DBMLParser  # error  # noqa: B018
sg.scaan()  # error
