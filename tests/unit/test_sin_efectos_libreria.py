"""La librería no escribe en la consola, no termina el proceso ni configura el logging.

CLAUDE.md: "Librería sin print(), sin sys.exit() y sin configurar logging global (logger
por módulo + NullHandler). La salida a consola vive solo en cli.py". La 0.0.5 ya lo
cumple (M1); esta prueba lo fija para que la Fase 1 no lo rompa al agregar la fachada.
Revisa el código, no los docstrings: un ``>>> print(...)`` de un ejemplo no es una
llamada.
"""

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]

# La consola y el proceso son de la CLI
CLI = {"scavengr/cli.py", "scavengr/__main__.py"}

# Obsoleta desde la 0.0.5 (CHANGELOG, Deprecated) y se retira en la 0.7
PERMITIDAS = {("scavengr/utils/ui_helpers.py", "provide_user_feedback", "print")}


def _llamada(nodo: ast.Call) -> str:
    return ast.unparse(nodo.func)


def _es_logger_raiz(objeto: ast.expr) -> bool:
    """``logging.root``, ``logging.getLogger()`` o ``logging.getLogger("")``."""
    texto = ast.unparse(objeto)
    if texto in ("logging.root", "root"):
        return True
    if isinstance(objeto, ast.Call) and ast.unparse(objeto.func).endswith("getLogger"):
        if not objeto.args:
            return True
        primero = objeto.args[0]
        return isinstance(primero, ast.Constant) and primero.value in ("", "root", None)
    return False


def _efectos(arbol: ast.AST):
    """(función que lo contiene, efecto, línea) de cada efecto prohibido."""
    pila = []

    class Visitante(ast.NodeVisitor):
        def visit_FunctionDef(self, nodo):
            pila.append(nodo.name)
            self.generic_visit(nodo)
            pila.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, nodo):
            nombre = _llamada(nodo)
            funcion = pila[-1] if pila else "<módulo>"
            if nombre in ("print", "exit", "quit"):
                hallados.append((funcion, nombre, nodo.lineno))
            elif nombre in ("sys.exit", "os._exit"):
                hallados.append((funcion, nombre, nodo.lineno))
            elif nombre.endswith("basicConfig"):
                hallados.append((funcion, "logging.basicConfig", nodo.lineno))
            elif (
                isinstance(nodo.func, ast.Attribute)
                and nodo.func.attr in ("addHandler", "setLevel")
                and _es_logger_raiz(nodo.func.value)
            ):
                hallados.append((funcion, f"raíz.{nodo.func.attr}", nodo.lineno))
            self.generic_visit(nodo)

    hallados = []
    Visitante().visit(arbol)
    return hallados


def test_la_libreria_no_imprime_ni_termina_ni_configura_el_logging_global():
    encontrados = []
    for archivo in sorted((RAIZ / "scavengr").rglob("*.py")):
        ruta = archivo.relative_to(RAIZ).as_posix()
        if ruta in CLI:
            continue
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for funcion, efecto, linea in _efectos(arbol):
            if (ruta, funcion, efecto) in PERMITIDAS:
                continue
            encontrados.append(f"{ruta}:{linea} {efecto} en {funcion}")
    assert encontrados == []


def test_la_prueba_detecta_cada_efecto():
    """La prueba de arriba no pasa por no mirar: cada efecto prohibido se detecta."""
    codigo = """
import logging, sys, os
def f():
    print("x")
    sys.exit(1)
    os._exit(1)
    exit()
    logging.basicConfig()
    logging.getLogger().addHandler(None)
    logging.getLogger("").setLevel(10)
    logging.root.addHandler(None)
    logging.getLogger("scavengr").addHandler(None)
"""
    efectos = [e for _, e, _ in _efectos(ast.parse(codigo))]
    assert efectos == [
        "print",
        "sys.exit",
        "os._exit",
        "exit",
        "logging.basicConfig",
        "raíz.addHandler",
        "raíz.setLevel",
        "raíz.addHandler",
    ]
