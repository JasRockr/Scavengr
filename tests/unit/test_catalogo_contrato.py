"""El catálogo ``scavengr.catalog/v2``: modelo, contrato y lo que produce ``extract``.

Decisiones del autor (21 dic 2026, revisión D11 del plan de la Fase 1): claves en
inglés, tablas anidadas con sus columnas, PK, FK, índices y restricciones UNIQUE,
``null`` explícito, códigos estables en ``unextracted`` y ``warnings`` (con el mensaje
en español y los objetos afectados).

30 dic 2026 (PR 2c2): v1 era cerrado (``additionalProperties: false``), así que un
campo opcional nuevo hacía que la 0.5.0 rechazara el catálogo. v2 es extensible:
acepta y conserva las claves que no conoce, salvo las de conexión, credenciales y
valores de las filas, que rechaza en cualquier nivel. Scavengr sigue leyendo v1.
"""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from scavengr.application.classification import classify_catalog

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = RAIZ / "schemas" / "catalog" / "v2.json"
ESQUEMA_V1 = RAIZ / "schemas" / "catalog" / "v1.json"
DORADOS = sorted((RAIZ / "tests" / "fixtures" / "catalog").glob("*.json"))

# Huella del esquema de v1 publicado con la 0.5.0
V1_SHA256 = "082b6882b4501238dbc446ac1c53a5267832f5b5b173a7667dccd808a0e39906"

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
        "schema_version": "scavengr.catalog/v2",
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
                        "classification": None,
                    }
                ],
                "primary_key": {"name": None, "columns": ["id"]},
                "foreign_keys": [],
                "unique_constraints": [],
                "indexes": [],
                "stats": None,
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
            esquema["$id"] == "https://scavengr.jsonrivera.dev/schemas/catalog/v2.json"
        )
        assert esquema["properties"]["schema_version"]["const"] == (
            "scavengr.catalog/v2"
        )

    def test_v2_es_extensible_y_cierra_las_claves_prohibidas(self):
        columna = _catalogo().json_schema()["$defs"]["Column"]
        assert columna["additionalProperties"] is True
        prohibidas = columna["propertyNames"]["not"]["enum"]
        assert {"host", "password", "sample"} <= set(prohibidas)

    def test_el_esquema_de_v1_sigue_publicado_tal_cual(self):
        """El contrato que lee la 0.5.0 no cambia: v2 va en otro archivo."""
        import hashlib

        v1 = json.loads(ESQUEMA_V1.read_text(encoding="utf-8"))
        assert v1["$id"].endswith("/schemas/catalog/v1.json")
        assert v1["$defs"]["Column"]["additionalProperties"] is False
        huella = hashlib.sha256(ESQUEMA_V1.read_bytes()).hexdigest()
        assert huella == V1_SHA256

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
            {"schema_version": "scavengr.catalog/v3"},
            {"source": {"engine": "postgresql", "database": "scv", "host": "db"}},
            {"source": {"engine": "postgresql", "database": "scv", "Port": 5432}},
            {"futuro": {"conexion": {"DB-Password": "x"}}},
            {"futuro": [{"client_secret": "x"}]},
            {"futuro": {"sample": [1, 2]}},
            {"source": {"engine": "oracle", "database": "scv", "server_version": None}},
            {"extracted_at": "2026-12-21T19:41:47"},
        ],
        ids=[
            "version-desconocida",
            "host",
            "puerto",
            "contrasena-anidada",
            "secreto-en-lista",
            "valores-de-filas",
            "motor",
            "fecha-sin-zona",
        ],
    )
    def test_rechaza_lo_que_no_es_v2(self, cambio):
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(_minimo(**cambio)))

    def test_lee_v1_como_v2(self):
        datos = _minimo(schema_version="scavengr.catalog/v1")
        for columna in datos["tables"][0]["columns"]:
            del columna["classification"]
        catalogo = _catalogo().parse_catalog(json.dumps(datos))
        assert catalogo.schema_version == "scavengr.catalog/v2"
        assert json.loads(catalogo.to_json()) == _minimo()

    def test_conserva_las_claves_que_no_conoce(self):
        datos = _minimo(futuro={"version": 3})
        datos["tables"][0]["columns"][0]["nueva"] = [1, "dos"]
        catalogo = _catalogo().parse_catalog(json.dumps(datos))
        assert json.loads(catalogo.to_json()) == datos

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


# --- Lo que arma la fuente y el DBML que se escribe de él ---------------------------


def _tabla(catalogo, schema, name):
    return next(t for t in catalogo.tables if (t.schema_name, t.name) == (schema, name))


def _ventas():
    """Tablas de ventas del laboratorio, con la FK compuesta y la vista."""
    from tests.unit.fuente_falsa import catalogo, col, fk, indice, tabla

    return catalogo(
        tabla(
            "ventas",
            "items",
            [col("pedido_id", "bigint", nullable=False), col("linea", nullable=False)],
            pk=["pedido_id", "linea"],
        ),
        tabla(
            "ventas",
            "items_hist",
            [col("pedido_id", "bigint", nullable=False), col("linea", nullable=False)],
            fks=[
                fk(
                    ["pedido_id", "linea"],
                    "ventas",
                    "items",
                    ["pedido_id", "linea"],
                    "fk_hist",
                )
            ],
        ),
        tabla(
            "ventas",
            "pedidos",
            [
                col("id", "bigint", nullable=False),
                col(
                    "estado", "character varying(20)", default="'nuevo'", comment="Fase"
                ),
            ],
            pk=["id"],
            pk_nombre="pedidos_pkey",
            indices=[indice("idx_lower", [("expr", "lower(estado)")], method="btree")],
            comment="Pedidos",
        ),
        tabla("ventas", "v_resumen", [col("total", "numeric")], kind="view"),
        no_extraidos=[("trigger", "ventas.pedidos.tg_auditoria")],
    )


class TestEstadisticasReservadas:
    """Filas y espacio por tabla (decisión del autor, 22 dic 2026): el campo
    ``stats`` se reserva en v1 antes de la 0.5.0 y se llena en la Fase 2. Así un
    lector de la 0.5 no rechaza los catálogos que lo traigan."""

    STATS = {
        "rows": 1200,
        "rows_exact": False,
        "data_bytes": 8192,
        "index_bytes": 16384,
        "total_bytes": 32768,
        "source": "pg_class",
        "as_of": "2026-12-22T09:00:00-05:00",
    }

    def _con_stats(self, stats):
        datos = _minimo()
        datos["tables"][0]["stats"] = stats
        return datos

    def test_un_catalogo_sin_stats_sigue_valiendo(self):
        datos = _minimo()
        del datos["tables"][0]["stats"]
        assert _catalogo().parse_catalog(json.dumps(datos)).tables[0].stats is None

    def test_stats_completas(self):
        stats = (
            (_catalogo().parse_catalog(json.dumps(self._con_stats(self.STATS))))
            .tables[0]
            .stats
        )
        assert (stats.rows, stats.rows_exact, stats.source) == (1200, False, "pg_class")
        assert (stats.data_bytes, stats.index_bytes, stats.total_bytes) == (
            8192,
            16384,
            32768,
        )
        assert stats.as_of == datetime(2026, 12, 22, 14, 0, tzinfo=UTC)

    def test_lo_desconocido_va_como_null(self):
        """Un motor puede no dar el tamaño o la fecha: ``null``, nunca un cero."""
        stats = {"rows": None, "source": "sys.dm_db_partition_stats"}
        tabla = _catalogo().parse_catalog(json.dumps(self._con_stats(stats))).tables[0]
        escrito = json.loads(
            _catalogo()
            .Catalog(
                **{
                    **_minimo(),
                    "tables": [tabla],
                }
            )
            .to_json()
        )["tables"][0]["stats"]
        assert escrito == {
            "rows": None,
            "rows_exact": False,
            "data_bytes": None,
            "index_bytes": None,
            "total_bytes": None,
            "source": "sys.dm_db_partition_stats",
            "as_of": None,
        }

    @pytest.mark.parametrize(
        "cambio",
        [
            {"rows": -1},
            {"data_bytes": -5},
            {"source": None},
            {"as_of": "2026-12-22T09:00:00"},
            {"sample": [1, 2]},
        ],
        ids=[
            "filas-negativas",
            "bytes-negativos",
            "sin-origen",
            "fecha-sin-zona",
            "valores-de-filas",
        ],
    )
    def test_rechaza_stats_invalidas(self, cambio):
        stats = {**self.STATS, **cambio}
        if cambio.get("source", "") is None:
            del stats["source"]
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(self._con_stats(stats)))

    def test_codigo_de_aviso_para_estadisticas_ocultas(self):
        aviso = {"code": "hidden_statistics", "message": "x", "objects": ["dbo.t"]}
        catalogo = _catalogo().parse_catalog(json.dumps(_minimo(warnings=[aviso])))
        assert catalogo.warnings[0].code == "hidden_statistics"

    def test_la_fuente_todavia_no_las_llena(self):
        """Se llenan en la Fase 2: hoy ningún catálogo del laboratorio las trae."""
        for dorado in DORADOS:
            datos = json.loads(dorado.read_text(encoding="utf-8"))
            assert {t["stats"] for t in datos["tables"]} == {None}, dorado.name

    def test_el_esquema_publicado_las_describe(self):
        esquema = json.loads(ESQUEMA.read_text(encoding="utf-8"))
        assert "TableStats" in esquema["$defs"]
        assert "hidden_statistics" in json.dumps(esquema["$defs"]["CatalogWarning"])


class TestOrigenDesconocido:
    """Un catálogo leído de un DBML que no trae el de Scavengr (decisión del autor,
    23 dic 2026): motor, base y fecha de extracción admiten ``null`` y el aviso
    ``from_dbml`` dice que viene de un DBML y qué le falta. Se ajusta antes de la
    0.5.0; las claves siguen presentes."""

    def _sin_origen(self):
        return _minimo(
            source={"engine": None, "database": None, "server_version": None},
            extracted_at=None,
            warnings=[{"code": "from_dbml", "message": "x", "objects": []}],
        )

    def test_motor_base_y_fecha_pueden_ir_null(self):
        catalogo = _catalogo().parse_catalog(json.dumps(self._sin_origen()))
        assert (catalogo.source.engine, catalogo.source.database) == (None, None)
        assert catalogo.extracted_at is None
        assert catalogo.warnings[0].code == "from_dbml"

    def test_se_escriben_como_null(self):
        catalogo = _catalogo().parse_catalog(json.dumps(self._sin_origen()))
        datos = json.loads(catalogo.to_json())
        assert datos["source"] == {
            "engine": None,
            "database": None,
            "server_version": None,
        }
        assert datos["extracted_at"] is None

    @pytest.mark.parametrize("clave", ["engine", "database"])
    def test_la_clave_sigue_siendo_obligatoria(self, clave):
        datos = self._sin_origen()
        del datos["source"][clave]
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(datos))

    def test_la_fecha_sigue_siendo_obligatoria(self):
        datos = self._sin_origen()
        del datos["extracted_at"]
        with pytest.raises(_catalogo().InvalidCatalog):
            _catalogo().parse_catalog(json.dumps(datos))

    def test_el_esquema_publicado_lo_describe(self):
        import jsonschema

        esquema = json.loads(ESQUEMA.read_text(encoding="utf-8"))
        jsonschema.validate(self._sin_origen(), esquema)
        assert "from_dbml" in json.dumps(esquema["$defs"]["CatalogWarning"])


class TestAvisosDeLaFuente:
    """Los avisos con código que arma la fuente (``inspector._warnings``)."""

    def _avisos(self, tablas=(), problemas=(), no_extraidos=()):
        from scavengr.infrastructure.source import inspector

        return inspector._warnings(
            list(tablas), list(problemas), list(no_extraidos), [], []
        )

    def test_aviso_estructurado_del_escaner(self):
        from scavengr.catalog import CatalogWarning

        problema = CatalogWarning(
            code="hidden_defaults",
            message=(
                "No se ven los valores por defecto de 1 columna (ventas.pedidos.estado)"
            ),
            objects=["ventas.pedidos.estado"],
        )
        assert problema in self._avisos(_ventas().tables, [problema])

    def test_sin_pk_visible(self):
        from tests.unit.fuente_falsa import col, tabla

        avisos = self._avisos([tabla("public", "t", [col("id")])])
        assert [a.code for a in avisos] == ["no_primary_keys"]
        assert avisos[0].objects == ["public.t"]

    def test_una_vista_sin_pk_no_cuenta(self):
        """Una vista no tiene PK: el aviso mira solo las tablas."""
        from tests.unit.fuente_falsa import col, tabla

        avisos = self._avisos([tabla("public", "v", [col("id")], kind="view")])
        assert [a.code for a in avisos] == ["no_tables"]

    def test_no_extraidos_con_codigo_estable(self):
        from scavengr.infrastructure.source import inspector

        pares = [("vista", "ventas.v_resumen"), ("tabla particionada", "public.e")]
        assert [(u.kind, u.name) for u in inspector.catalog_unextracted(pares)] == [
            ("view", "ventas.v_resumen"),
            ("partitioned_table", "public.e"),
        ]
        (aviso,) = [
            a for a in self._avisos(no_extraidos=pares) if a.code == "unextracted"
        ]
        assert aviso.objects == ["ventas.v_resumen", "public.e"]

    def test_etiqueta_desconocida_no_corta_ni_se_pierde(self):
        from scavengr.infrastructure.source import inspector

        (item,) = inspector.catalog_unextracted([("secuencia", "public.s")])
        assert (item.kind, item.name) == ("other", "public.s")

    def test_fk_hacia_una_tabla_fuera_del_catalogo(self):
        from tests.unit.fuente_falsa import col, fk, tabla

        pedidos = tabla(
            "ventas",
            "pedidos",
            [col("id")],
            pk=["id"],
            fks=[fk(["id"], "rrhh", "clientes", ["id"], "fk_x")],
        )
        (aviso,) = [
            a for a in self._avisos([pedidos]) if a.code == "fk_outside_catalog"
        ]
        assert aviso.objects == ["ventas.pedidos -> rrhh.clientes"]

    def test_todas_las_etiquetas_de_los_escaneres_tienen_codigo(self):
        """Cada etiqueta de objeto no extraído (la lista que usa la consola) tiene su
        código estable."""
        from scavengr.catalog import UNEXTRACTED_KINDS
        from scavengr.core.catalog_warnings import UNEXTRACTED_PLURALS

        assert set(UNEXTRACTED_PLURALS) == set(UNEXTRACTED_KINDS)


class TestDelCatalogoAlDbml:
    """El DBML que ``DBMLFormatter`` escribe directo del catálogo (PR 1d)."""

    def _dbml(self, catalogo=None):
        from scavengr.infrastructure.formatters import DBMLFormatter

        formatter = DBMLFormatter(catalogo or _ventas())
        return formatter.format(), formatter

    @staticmethod
    def _bloque(dbml, tabla):
        return dbml.split(f"Table {tabla} {{", 1)[1].split("\n}", 1)[0]

    def test_la_vista_va_como_tabla_con_nota(self):
        dbml, formatter = self._dbml()
        assert [line for line in dbml.splitlines() if line.startswith("Table ")] == [
            "Table ventas.items {",
            "Table ventas.items_hist {",
            "Table ventas.pedidos {",
            "Table ventas.v_resumen {",
        ]
        assert "Note: 'Vista en la base'" in self._bloque(dbml, "ventas.v_resumen")
        assert formatter.unextracted == [("trigger", "ventas.pedidos.tg_auditoria")]

    def test_tabla_particionada_y_su_particion(self):
        from tests.unit.fuente_falsa import catalogo, col, tabla

        dbml, formatter = self._dbml(
            catalogo(
                tabla("public", "eventos", [col("id")], kind="partitioned_table"),
                tabla(
                    "public",
                    "eventos_2026",
                    [col("id")],
                    kind="partition",
                    partition_of="public.eventos",
                ),
            )
        )
        assert "Note: 'Tabla particionada'" in self._bloque(dbml, "public.eventos")
        assert "Note: 'Partición de public.eventos'" in self._bloque(
            dbml, "public.eventos_2026"
        )
        assert formatter.unextracted == []

    def test_pk_compuesta_en_el_orden_de_la_restriccion(self):
        dbml, _ = self._dbml()
        items = self._bloque(dbml, "ventas.items")
        assert "pedido_id bigint [pk, not null]" in items
        assert "linea integer [pk, not null]" in items

    def test_fk_compuesta_en_orden(self):
        dbml, formatter = self._dbml()
        assert (
            "Ref: ventas.items_hist.(pedido_id, linea) > "
            "ventas.items.(pedido_id, linea)" in dbml
        )
        assert formatter.counts.relationships == 1

    def test_indice_por_expresion(self):
        dbml, formatter = self._dbml()
        assert "(`lower(estado)`) [type: btree, name: 'idx_lower']" in self._bloque(
            dbml, "ventas.pedidos"
        )
        assert formatter.counts.indexes == 1

    def test_columna_con_tipo_default_y_comentario(self):
        dbml, _ = self._dbml()
        pedidos = self._bloque(dbml, "ventas.pedidos")
        assert "estado varchar(20) [default: `'nuevo'`, note: 'Fase']" in pedidos
        assert "Note: 'Pedidos'" in pedidos

    def test_columna_de_pk_que_la_tabla_no_muestra(self):
        from tests.unit.fuente_falsa import catalogo, col, tabla

        dbml, formatter = self._dbml(
            catalogo(tabla("rrhh", "z", [col("nombre", "text")], pk=["id"]))
        )
        assert "// PK de rrhh.z: (id)" in dbml
        assert any("rrhh.z" in gap for gap in formatter.gaps)

    def test_etiqueta_desconocida_en_el_dbml(self):
        from tests.unit.fuente_falsa import catalogo

        dbml, formatter = self._dbml(catalogo(no_extraidos=[("secuencia", "public.s")]))
        assert formatter.unextracted == [("otro objeto", "public.s")]
        assert "//   otro objeto: public.s" in dbml

    def test_avisos_del_encabezado(self):
        """Los no extraídos y las FK hacia fuera los dice el DBML a su manera."""
        assert [w.code for w in _ventas().warnings] == ["unextracted"]
        _, formatter = self._dbml()
        assert formatter.visibility_warnings == []


class TestExtractConElCatalogo:
    def test_el_resultado_trae_el_catalogo(self, tmp_path):
        from scavengr.application import ExtractMetadata
        from tests.unit.fuente_falsa import fuente

        catalogo = _ventas()
        with fuente(catalogo):
            result = ExtractMetadata(dict(CONFIG)).execute(str(tmp_path / "e.dbml"))
        assert result.success, result.error_message
        # El de la fuente, con la clasificación de cada columna (D4)
        assert result.catalog == classify_catalog(catalogo)
        assert result.warnings == [
            "La base tiene objetos que esta versión no extrae: 1 trigger. Van "
            "listados al inicio del DBML."
        ]

    def test_sin_host_puerto_usuario_ni_contrasena(self, tmp_path):
        from scavengr.application import ExtractMetadata
        from tests.unit.fuente_falsa import fuente

        with fuente(_ventas()):
            result = ExtractMetadata(dict(CONFIG)).execute(str(tmp_path / "e.dbml"))
        texto = result.catalog.to_json()
        for secreto in ("db.interna", "5433", "lector", "Secreto"):
            assert secreto not in texto, secreto
