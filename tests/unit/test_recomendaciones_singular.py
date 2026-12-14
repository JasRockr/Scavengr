"""Las recomendaciones del informe concuerdan en número (PR 10f).

Con una sola tabla, el informe decía "1 tablas sin relaciones - Revisar diseño" (lo
mostró el ejemplo del docstring de ``StatisticsAnalyzerService`` al ejecutarlo).
"""

from scavengr.core.entities import Column, DatabaseSchema, Table
from scavengr.core.services import StatisticsAnalyzerService


def _recomendaciones(tablas):
    stats = StatisticsAnalyzerService().analyze_schema(
        DatabaseSchema(tables=tablas, relationships=[], indexes=[])
    )
    return [r["recomendacion"] for r in stats["recomendaciones"]]


def test_una_tabla_sin_pk_ni_relaciones_y_un_campo_critico():
    tabla = Table(
        name="pagos",
        columns=[Column(name="tarjeta_credito", type="varchar(19)")],
    )
    textos = _recomendaciones([tabla])
    assert "Definir clave primaria en 1 tabla sin PK" in textos
    assert "1 tabla sin relaciones - Revisar diseño" in textos
    assert any(t.startswith("1 campo crítico detectado") for t in textos), textos
    assert not any("1 tablas" in t or "1 campos" in t for t in textos)


def test_varias_en_plural():
    tablas = [
        Table(
            name=f"t{i}", columns=[Column(name="tarjeta_credito", type="varchar(19)")]
        )
        for i in range(2)
    ]
    textos = _recomendaciones(tablas)
    assert "Definir claves primarias en 2 tablas sin PK" in textos
    assert "2 tablas sin relaciones - Revisar diseño" in textos
    assert any(t.startswith("2 campos críticos detectados") for t in textos), textos
