"""El catálogo ``scavengr.catalog/v1``: modelo, contrato y lo que produce ``extract``.

Decisiones del autor (21 dic 2026, revisión D11 del plan de la Fase 1): claves en
inglés, tablas anidadas con sus columnas, PK, FK, índices y restricciones UNIQUE,
``null`` explícito, códigos estables en ``unextracted`` y ``warnings`` (con el mensaje
en español y los objetos afectados), y v1 solo admite campos opcionales nuevos.
"""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = RAIZ / "schemas" / "catalog" / "v1.json"
DORADOS = sorted((RAIZ / "tests" / "fixtures" / "catalog").glob("*.json"))

CONFIG = {
    "type": "postgresql",
    "host": "db.interna",
    "port": 5433,
    "name": "scv",
    "user": "lector",
    "password": "Secreto!;x=1",
}


def _catalogo():
    from scavengr import catalog

    return catalog


def _minimo(**cambios):
    datos = {
        "schema_version": "scavengr.catalog/v1",
        "generator": {"name": "scavengr", "version": "0.5.0"},
        "source": {"engine": "postgresql", "database": "scv", "server_version": None},
        "extracted_at": "2026-12-21T19:41:47Z",
        "tables": [
            {
                "schema": "ventas",
                "name": "pedidos",
                "kind": "table",
                "partition_of": None,
                "comment": None,
                "columns": [
                    {
                        "name": "id",
                        "position": 1,
                        "type": "bigint",
                        "nullable": False,
                        "default": None,
                        "comment": None,
                    }
                ],
                "primary_key": {"name": None, "columns": ["id"]},
                "foreign_keys": [],
                "unique_constraints": [],
                "indexes": [],
            }
        ],
        "unextracted": [],
        "warnings": [],
    }
    datos.update(cambios)
    return datos


class TestContrato:
    def test_el_esquema_publicado_es_el_del_modelo(self):
        """Si el modelo cambia, el JSON Schema publicado tiene que cambiar en el mismo
        PR (y, si no es solo un campo opcional nuevo, pasar a v2)."""
        publicado = json.loads(ESQUEMA.read_text(encoding="utf-8"))
        assert publicado == _catalogo().json_schema()

    def test_el_esquema_tiene_id_y_version(self):
        esquema = _catalogo().json_schema()
        assert (
            esquema["$id"] == "https://scavengr.jsonrivera.dev/schemas/catalog/v1.json"
        )
        assert esquema["properties"]["schema_version"]["const"] == (
            "scavengr.catalog/v1"
        )

    def test_el_sitio_publica_el_esquema(self):
        workflow = (RAIZ / ".github/workflows/docs.yml").read_text(encoding="utf-8")
        assert "cp -r schemas _site/" in workflow

    @pytest.mark.parametrize("dorado", DORADOS, ids=lambda p: p.stem)
    def test_los_catalogos_dorados_validan_contra_el_esquema(self, dorado):
        """Un consumidor sin Python (jsonschema) acepta lo que escribe Scavengr."""
        import jsonschema

        datos = json.loads(dorado.read_text(encoding="utf-8"))
        jsonschema.validate(datos, json.loads(ESQUEMA.read_text(encoding="utf-8")))
        _catalogo().parse_catalog(dorado.read_text(encoding="utf-8"))

    def test_hay_catalogos_dorados_de_los_tres_motores(self):
        motores = {p.stem.split("_")[0] for p in DORADOS}
        assert motores == {"postgresql", "mysql", "mssql"}


class TestModelo:
    def test_un_catalogo_minimo_es_valido(self):
        catalogo = _catalogo().parse_catalog(json.dumps(_minimo()))
        tabla = catalogo.tables[0]
        assert (tabla.schema_name, tabla.name) == ("ventas", "pedidos")
        assert catalogo.extracted_at == datetime(2026, 12, 21, 19, 41, 47, tzinfo=UTC)

    def test_null_explicito_al_escribir(self):
        catalogo = _catalogo().parse_catalog(json.dumps(_minimo()))
        escrito = json.loads(catalogo.to_json())
        assert escrito["tables"][0]["comment"] is None
        assert escrito["tables"][0]["schema"] == "ventas"
        assert escrito == json.loads(json.dumps(_minimo()))

    @pytest.mark.parametrize(
        "cambio",
        [
            {"schema_version": "scavengr.catalog/v2"},
            {"extra": 1},
            {"source": {"engine": "postgresql", "database": "scv", "host": "db"}},
            {"source": {"engine": "oracle", "database": "scv", "server_version": None}},
            {"extracted_at": "2026-12-21T19:41:47"},
        ],
        ids=["version", "campo-extra", "host", "motor", "fecha-sin-zona"],
    )
    def test_rechaza_lo_que_no_es_v1(self, cambio):
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(_minimo(**cambio)))

    def test_invalid_catalog_es_un_error_de_scavengr(self):
        from scavengr.utils import InvalidCatalog, ScavengrError

        assert issubclass(InvalidCatalog, ScavengrError)
        assert issubclass(InvalidCatalog, ValueError)
        assert _catalogo().InvalidCatalog is InvalidCatalog

    def test_json_mal_formado(self):
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog("{")

    def test_fecha_con_otra_zona_pasa_a_utc(self):
        bogota = timezone(timedelta(hours=-5))
        datos = _minimo(extracted_at=datetime(2026, 12, 21, 14, 0, tzinfo=bogota))
        catalogo = _catalogo().Catalog.model_validate(datos)
        assert catalogo.extracted_at == datetime(2026, 12, 21, 19, 0, tzinfo=UTC)

    def test_tabla_repetida(self):
        datos = _minimo()
        datos["tables"] = datos["tables"] * 2
        with pytest.raises(_catalogo().InvalidCatalog, match="ventas.pedidos"):
            _catalogo().parse_catalog(json.dumps(datos))

    def test_misma_tabla_en_dos_esquemas_no_es_repetida(self):
        datos = _minimo()
        otra = dict(datos["tables"][0], schema="rrhh")
        datos["tables"] = [datos["tables"][0], otra]
        assert len(_catalogo().parse_catalog(json.dumps(datos)).tables) == 2

    def test_fk_con_columnas_desparejas(self):
        datos = _minimo()
        datos["tables"][0]["foreign_keys"] = [
            {
                "name": "fk",
                "columns": ["a", "b"],
                "referred_schema": "ventas",
                "referred_table": "items",
                "referred_columns": ["a"],
            }
        ]
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(datos))

    @pytest.mark.parametrize(
        "elemento",
        [{"column": None, "expression": None}, {"column": "a", "expression": "b"}],
    )
    def test_elemento_de_indice_es_columna_o_expresion(self, elemento):
        datos = _minimo()
        datos["tables"][0]["indexes"] = [
            {
                "name": "i",
                "unique": False,
                "method": None,
                "elements": [elemento],
                "include": [],
            }
        ]
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(datos))

    def test_codigo_de_aviso_desconocido(self):
        datos = _minimo(warnings=[{"code": "otro", "message": "x", "objects": []}])
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(datos))


# --- Lo que produce extract (escáner simulado) ---------------------------------------

COLUMNAS = [
    ("ventas", "items", "pedido_id", "bigint", None, None, "NO", None),
    ("ventas", "items", "linea", "integer", None, None, "NO", None),
    ("ventas", "items_hist", "pedido_id", "bigint", None, None, "NO", None),
    ("ventas", "items_hist", "linea", "integer", None, None, "NO", None),
    ("ventas", "pedidos", "id", "bigint", None, None, "NO", None),
    ("ventas", "pedidos", "estado", "varchar", 20, None, "YES", "'nuevo'"),
]


def _scanner(pks=None, fks=None, avisos=(), problemas=(), no_extraidos=()):
    scanner = mock.MagicMock()
    scanner.get_tables.return_value = []
    scanner.get_columns.return_value = list(COLUMNAS)
    # La PK compuesta llega desordenada: el catálogo la ordena por posición
    scanner.get_primary_keys.return_value = (
        list(pks)
        if pks is not None
        else [
            ("ventas", "items", "linea", 2),
            ("ventas", "items", "pedido_id", 1),
            ("ventas", "pedidos", "id", 1),
        ]
    )
    scanner.get_foreign_keys.return_value = (
        list(fks)
        if fks is not None
        else [
            (
                "fk_hist",
                "ventas",
                "items_hist",
                "pedido_id",
                "ventas",
                "items",
                "pedido_id",
                1,
            ),
            ("fk_hist", "ventas", "items_hist", "linea", "ventas", "items", "linea", 2),
        ]
    )
    scanner.get_indexes.return_value = [
        ("ventas", "pedidos", "idx_lower", "btree", False, ["lower(estado)"], [True])
    ]
    scanner.get_visibility_warnings.return_value = list(avisos)
    scanner.get_visibility_issues.return_value = list(problemas)
    scanner.get_unextracted_objects.return_value = list(no_extraidos)
    scanner.get_security_warnings.return_value = []
    return scanner


def _extraer(scanner, tmp_path):
    from scavengr.application import ExtractMetadata

    with (
        mock.patch("scavengr.application.extract.create_connector"),
        mock.patch("scavengr.application.extract.create_scanner", return_value=scanner),
    ):
        result = ExtractMetadata(dict(CONFIG)).execute(str(tmp_path / "e.dbml"))
    assert result.success, result.error_message
    return result


def _tabla(catalogo, schema, name):
    return next(t for t in catalogo.tables if (t.schema_name, t.name) == (schema, name))


class TestExtractProduceElCatalogo:
    def test_el_resultado_trae_el_catalogo(self, tmp_path):
        catalogo = _extraer(_scanner(), tmp_path).catalog
        assert catalogo is not None
        assert catalogo.schema_version == "scavengr.catalog/v1"
        assert catalogo.source.engine == "postgresql"
        assert catalogo.source.database == "scv"
        assert catalogo.extracted_at.tzinfo is not None

    def test_pk_compuesta_en_el_orden_de_la_restriccion(self, tmp_path):
        catalogo = _extraer(_scanner(), tmp_path).catalog
        assert _tabla(catalogo, "ventas", "items").primary_key.columns == [
            "pedido_id",
            "linea",
        ]

    def test_fk_compuesta_en_orden(self, tmp_path):
        catalogo = _extraer(_scanner(), tmp_path).catalog
        (fk,) = _tabla(catalogo, "ventas", "items_hist").foreign_keys
        assert (fk.name, fk.columns, fk.referred_schema, fk.referred_table) == (
            "fk_hist",
            ["pedido_id", "linea"],
            "ventas",
            "items",
        )
        assert fk.referred_columns == ["pedido_id", "linea"]

    def test_indice_por_expresion(self, tmp_path):
        catalogo = _extraer(_scanner(), tmp_path).catalog
        (indice,) = _tabla(catalogo, "ventas", "pedidos").indexes
        assert indice.elements[0].expression == "lower(estado)"
        assert indice.elements[0].column is None

    def test_columna_con_tipo_completo_y_default(self, tmp_path):
        catalogo = _extraer(_scanner(), tmp_path).catalog
        estado = _tabla(catalogo, "ventas", "pedidos").columns[1]
        assert (estado.name, estado.position, estado.nullable) == ("estado", 2, True)
        assert estado.default == "'nuevo'"

    def test_sin_host_puerto_usuario_ni_contrasena(self, tmp_path):
        texto = _extraer(_scanner(), tmp_path).catalog.to_json()
        for secreto in ("db.interna", "5433", "lector", "Secreto"):
            assert secreto not in texto, secreto

    def test_no_extraidos_con_codigo_estable(self, tmp_path):
        scanner = _scanner(
            no_extraidos=[
                ("vista", "ventas.v_resumen"),
                ("tabla particionada", "public.e"),
            ]
        )
        catalogo = _extraer(scanner, tmp_path).catalog
        assert [(u.kind, u.name) for u in catalogo.unextracted] == [
            ("view", "ventas.v_resumen"),
            ("partitioned_table", "public.e"),
        ]
        (aviso,) = [w for w in catalogo.warnings if w.code == "unextracted"]
        assert aviso.objects == ["ventas.v_resumen", "public.e"]

    def test_aviso_estructurado_del_escaner(self, tmp_path):
        from scavengr.catalog import CatalogWarning

        problema = CatalogWarning(
            code="hidden_defaults",
            message=(
                "No se ven los valores por defecto de 1 columna (ventas.pedidos.estado)"
            ),
            objects=["ventas.pedidos.estado"],
        )
        scanner = _scanner(avisos=[problema.message], problemas=[problema])
        result = _extraer(scanner, tmp_path)
        assert problema.message in result.warnings
        assert problema in result.catalog.warnings

    def test_aviso_de_texto_sin_codigo_no_se_pierde(self, tmp_path):
        """Un escáner que solo da texto (uno propio, por ejemplo): el aviso llega
        igual."""
        scanner = _scanner(avisos=["No veo la tabla x"])
        (aviso,) = [
            w
            for w in _extraer(scanner, tmp_path).catalog.warnings
            if w.message == "No veo la tabla x"
        ]
        assert aviso.code == "limited_visibility"

    def test_sin_pk_visible(self, tmp_path):
        catalogo = _extraer(_scanner(pks=[]), tmp_path).catalog
        assert "no_primary_keys" in {w.code for w in catalogo.warnings}

    def test_fk_hacia_una_tabla_fuera_del_catalogo(self, tmp_path):
        fks = [("fk_x", "ventas", "pedidos", "id", "rrhh", "clientes", "id", 1)]
        catalogo = _extraer(_scanner(fks=fks), tmp_path).catalog
        (aviso,) = [w for w in catalogo.warnings if w.code == "fk_outside_catalog"]
        assert aviso.objects == ["ventas.pedidos -> rrhh.clientes"]
        # La FK es real: sigue en el catálogo
        assert _tabla(catalogo, "ventas", "pedidos").foreign_keys[0].referred_table == (
            "clientes"
        )

    def test_todas_las_etiquetas_de_los_escaneres_tienen_codigo(self):
        """Cada etiqueta de objeto no extraído (la lista que usa la consola) tiene su
        código estable."""
        from scavengr.application.extract import _UNEXTRACTED_PLURALS
        from scavengr.catalog import UNEXTRACTED_KINDS

        assert set(_UNEXTRACTED_PLURALS) == set(UNEXTRACTED_KINDS)

    def test_etiqueta_desconocida_no_corta_ni_se_pierde(self, tmp_path):
        scanner = _scanner(no_extraidos=[("secuencia", "public.s")])
        catalogo = _extraer(scanner, tmp_path).catalog
        assert [(u.kind, u.name) for u in catalogo.unextracted] == [
            ("other", "public.s")
        ]
