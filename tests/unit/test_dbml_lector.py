"""Leer un DBML al catálogo ``scavengr.catalog/v1`` (PR 1d2).

Decisiones del autor (23 y 24 dic 2026):

- El DBML que escribe Scavengr termina con el catálogo incrustado (JSON comprimido en
  base64, en líneas ``//``) y un hash del resto del archivo. Si el hash coincide, la
  lectura es exacta y no pasa por pydbml.
- Si el DBML se editó, las tablas se leen del DBML con pydbml y se avisa; el origen,
  los avisos y lo no extraído salen del bloque.
- Un DBML sin el bloque (dbdiagram, a mano, la 0.0.5) se lee con pydbml: motor, base y
  fecha van ``null`` si el DBML no los dice, con el aviso ``from_dbml``.
- Un DBML que pydbml rechaza da ``InvalidDBML`` con línea, columna y la sugerencia de
  ``scavengr validate``.
"""

import base64
import json
import zlib
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
DORADOS = sorted((RAIZ / "tests" / "fixtures" / "catalog").glob("*.json"))
MARCA = "// scavengr-catalog v1 sha256="


def _leer(texto):
    from scavengr.infrastructure.parsers import read_dbml

    return read_dbml(texto)


def _escribir(catalogo, **opciones):
    from scavengr.infrastructure.formatters import DBMLFormatter

    return DBMLFormatter(catalogo, **opciones).format()


def _catalogo(datos):
    from scavengr.catalog import Catalog

    return Catalog.model_validate(datos)


def _col(nombre, posicion, tipo="integer", **extra):
    return {
        "name": nombre,
        "position": posicion,
        "type": tipo,
        "nullable": extra.pop("nullable", True),
        "default": extra.pop("default", None),
        "comment": extra.pop("comment", None),
    }


def _tabla(esquema, nombre, columnas, **extra):
    return {
        "schema": esquema,
        "name": nombre,
        "kind": extra.pop("kind", "table"),
        "partition_of": extra.pop("partition_of", None),
        "comment": extra.pop("comment", None),
        "columns": columnas,
        "primary_key": extra.pop("primary_key", None),
        "foreign_keys": extra.pop("foreign_keys", []),
        "unique_constraints": extra.pop("unique_constraints", []),
        "indexes": extra.pop("indexes", []),
        "stats": extra.pop("stats", None),
    }


def _dificil():
    """Todo lo que DBML no puede llevar tal cual, en un solo catálogo."""
    columnas_ocultas = [f"public.t.c{i}" for i in range(14)]
    return _catalogo(
        {
            "schema_version": "scavengr.catalog/v1",
            "generator": {"name": "scavengr", "version": "0.5.0"},
            "source": {
                "engine": "postgresql",
                "database": "scv",
                "server_version": "16.4",
            },
            "extracted_at": "2026-12-23T15:04:05Z",
            "tables": [
                _tabla(
                    "public",
                    "clientes",
                    [
                        _col(
                            "id",
                            1,
                            "integer",
                            nullable=False,
                            default="nextval('clientes_id_seq'::regclass)",
                        ),
                        _col(
                            "nombre",
                            2,
                            "character varying(100)",
                            comment="Nombre\ncompleto\\",
                        ),
                        _col("alta", 3, "timestamp without time zone", default="NULL"),
                        _col('col"rara', 4, "text", default="( 'a'  )"),
                        _col("codigo", 5, "text", default="`x`"),
                    ],
                    comment="Maestro de clientes",
                    primary_key={"name": "clientes_pkey", "columns": ["id"]},
                    unique_constraints=[
                        {"name": "clientes_codigo_key", "columns": ["codigo"]},
                        {"name": "uq_nombre", "columns": ["nombre"]},
                    ],
                    indexes=[
                        {
                            "name": "clientes_codigo_key",
                            "unique": True,
                            "method": "btree",
                            "elements": [{"column": "codigo", "expression": None}],
                            "include": [],
                        },
                        {
                            "name": "idx_gin",
                            "unique": False,
                            "method": "gin",
                            "elements": [
                                {"column": None, "expression": "lower(`nombre`)"}
                            ],
                            "include": ["alta"],
                        },
                        {
                            "name": "idx_oculto",
                            "unique": False,
                            "method": None,
                            "elements": [{"column": "secreta", "expression": None}],
                            "include": [],
                        },
                    ],
                    stats={
                        "rows": 10,
                        "rows_exact": True,
                        "data_bytes": None,
                        "index_bytes": None,
                        "total_bytes": 8192,
                        "source": "count",
                        "as_of": None,
                    },
                ),
                _tabla(
                    "public",
                    "eventos",
                    [_col("id", 1, "bigint")],
                    kind="partitioned_table",
                ),
                _tabla(
                    "public",
                    "eventos_2026",
                    [_col("id", 1, "bigint")],
                    kind="partition",
                    partition_of="public.eventos",
                ),
                _tabla(
                    "ventas",
                    "v_resumen",
                    [_col("cliente_id", 1)],
                    kind="view",
                    comment="Vista en la base",
                ),
                _tabla(
                    "ventas",
                    'pe"didos',
                    [
                        _col("id", 1, nullable=False),
                        _col("cliente_id", 2),
                        _col("padre", 3),
                        _col("externo", 4),
                    ],
                    primary_key={"name": "pk_pedidos", "columns": ["id", "oculta"]},
                    foreign_keys=[
                        {
                            "name": "fk_cliente",
                            "columns": ["cliente_id"],
                            "referred_schema": "public",
                            "referred_table": "clientes",
                            "referred_columns": ["id"],
                        },
                        {
                            "name": "fk_a_si_misma",
                            "columns": ["padre"],
                            "referred_schema": "ventas",
                            "referred_table": 'pe"didos',
                            "referred_columns": ["padre"],
                        },
                        {
                            "name": "fk_fuera",
                            "columns": ["externo"],
                            "referred_schema": "otro",
                            "referred_table": "oculta",
                            "referred_columns": ["id"],
                        },
                    ],
                ),
                _tabla(
                    "rrhh",
                    "sin_columnas",
                    [],
                    primary_key={"name": "pk_sc", "columns": ["id"]},
                ),
            ],
            "unextracted": [
                {"kind": "trigger", "name": "public.tg_auditoria"},
                {"kind": "other", "name": "public.cosa"},
            ],
            "warnings": [
                {
                    "code": "hidden_defaults",
                    "message": "No se ven los valores por defecto de 14 columnas",
                    "objects": columnas_ocultas,
                },
                {
                    "code": "fk_outside_catalog",
                    "message": "1 FK desde o hacia tablas fuera",
                    "objects": ['ventas.pe"didos -> otro.oculta'],
                },
            ],
        }
    )


def _dorado(ruta):
    from scavengr.catalog import parse_catalog

    return parse_catalog(ruta.read_text(encoding="utf-8"))


class TestIdaYVuelta:
    """El DBML de Scavengr vuelve al catálogo sin perder nada, campo por campo."""

    @pytest.mark.parametrize("ruta", DORADOS, ids=[d.stem for d in DORADOS])
    def test_catalogos_del_laboratorio(self, ruta):
        catalogo = _dorado(ruta)
        assert _leer(_escribir(catalogo)) == catalogo

    def test_lo_que_dbml_no_puede_llevar(self):
        catalogo = _dificil()
        assert _leer(_escribir(catalogo)) == catalogo

    def test_con_fin_de_linea_de_windows(self):
        """Git en Windows puede pasar el archivo a CRLF: sigue siendo el mismo."""
        catalogo = _dificil()
        texto = _escribir(catalogo).replace("\n", "\r\n")
        assert _leer(texto) == catalogo

    def test_con_marca_de_orden_de_bytes(self):
        catalogo = _dificil()
        assert _leer("\ufeff" + _escribir(catalogo)) == catalogo

    def test_sin_aviso_si_no_se_perdio_nada(self):
        catalogo = _leer(_escribir(_dificil()))
        assert "from_dbml" not in {w.code for w in catalogo.warnings}

    def test_no_pasa_por_pydbml(self, monkeypatch):
        """Si el DBML no cambió, el catálogo sale del bloque: rápido con cualquier
        tamaño (pydbml tarda 85 s con 100 000 columnas)."""
        import pydbml

        def _no(*_a, **_k):
            raise AssertionError("no debía llamar a pydbml")

        monkeypatch.setattr(pydbml.PyDBML, "__new__", _no)
        catalogo = _dificil()
        assert _leer(_escribir(catalogo)) == catalogo


class TestBloque:
    """El bloque que el escritor agrega al final del DBML."""

    def test_va_al_final_con_su_marca(self):
        texto = _escribir(_dificil())
        lineas = texto.rstrip("\n").splitlines()
        marca = next(i for i, linea in enumerate(lineas) if linea.startswith(MARCA))
        assert all(linea.startswith("//") for linea in lineas[marca:])
        assert len(lineas[marca]) == len(MARCA) + 64

    def test_explica_que_es(self):
        texto = _escribir(_dificil())
        assert "// Catálogo scavengr.catalog/v1 de este DBML" in texto

    def test_lineas_cortas(self):
        lineas = _escribir(_dificil()).splitlines()
        marca = next(i for i, linea in enumerate(lineas) if linea.startswith(MARCA))
        assert all(len(linea) <= 80 for linea in lineas[marca + 1 :])

    def test_se_puede_omitir(self):
        texto = _escribir(_dificil(), embed_catalog=False)
        assert MARCA not in texto
        assert "Catálogo scavengr.catalog/v1" not in texto

    def test_no_cuenta_en_la_cabecera(self):
        from datetime import datetime

        fecha = datetime(2026, 12, 23, 10, 0)
        con = _escribir(_dificil(), generated_at=fecha)
        sin = _escribir(_dificil(), generated_at=fecha, embed_catalog=False)
        assert con.startswith(sin)

    def test_el_dbml_sigue_siendo_valido(self):
        from scavengr.infrastructure.parsers.dbml_syntax import check_dbml

        for ruta in DORADOS:
            assert check_dbml(_escribir(_dorado(ruta))) is None, ruta.stem

    def test_solo_lleva_lo_que_lleva_el_catalogo(self):
        """El bloque es el catálogo: sin host, puerto, usuario ni contraseña."""
        texto = _escribir(_dificil())
        datos = json.loads(_contenido_del_bloque(texto))
        assert datos == json.loads(_dificil().model_dump_json(by_alias=True))


def _contenido_del_bloque(texto):
    lineas = texto.splitlines()
    marca = next(i for i, linea in enumerate(lineas) if linea.startswith(MARCA))
    datos = "".join(
        linea[3:]
        for linea in lineas[marca + 1 :]
        if linea.startswith("// ") and " " not in linea[3:]
    )
    return zlib.decompress(base64.b64decode(datos)).decode("utf-8")


def _con_bloque(texto, contenido):
    """Cambia los datos del bloque por ``contenido`` y deja el hash como estaba."""
    lineas = texto.rstrip("\n").splitlines()
    marca = next(i for i, linea in enumerate(lineas) if linea.startswith(MARCA))
    cabeza = [linea for linea in lineas[: marca + 1]]
    explicacion = [
        linea for linea in lineas[marca + 1 :] if " " in linea[3:] or linea == "//"
    ]
    datos = base64.b64encode(contenido).decode("ascii")
    trozos = [f"// {datos[i : i + 76]}" for i in range(0, len(datos), 76)]
    return "\n".join(cabeza + explicacion + trozos) + "\n"


def _avisos(catalogo, codigo="from_dbml"):
    return [w for w in catalogo.warnings if w.code == codigo]


class TestDBMLEditado:
    """Si el DBML cambió después de escribirse, las tablas salen del DBML."""

    def _editado(self):
        texto = _escribir(_dificil())
        return texto.replace(
            "Table rrhh.sin_columnas", "Table rrhh.nueva {\n  id int\n}\n\n// x", 1
        ).replace(
            "Table public.eventos {",
            "Table public.eventos {\n  agregada text",
            1,
        )

    def test_las_tablas_salen_del_dbml(self):
        catalogo = _leer(self._editado())
        eventos = next(t for t in catalogo.tables if t.name == "eventos")
        assert [c.name for c in eventos.columns] == ["agregada", "id"]

    def test_el_origen_y_los_avisos_salen_del_bloque(self):
        original = _dificil()
        catalogo = _leer(self._editado())
        assert catalogo.source == original.source
        assert catalogo.extracted_at == original.extracted_at
        assert catalogo.unextracted == original.unextracted
        for aviso in original.warnings:
            assert aviso in catalogo.warnings

    def test_lo_avisa(self):
        """Primero el aviso de la edición; después, lo que el DBML no representa (el
        tipo gin va en la nota de su índice)."""
        avisos = _avisos(_leer(self._editado()))
        assert "cambió después de que Scavengr lo escribiera" in avisos[0].message
        assert avisos[1].objects == ["nota del índice idx_gin de public.clientes"]

    def test_lo_agregado_despues_del_bloque_no_se_ignora(self):
        """El hash cubre lo anterior al bloque: una tabla agregada al final cuenta
        como edición."""
        texto = _escribir(_dificil()) + "\nTable public.al_final {\n  id int\n}\n"
        catalogo = _leer(texto)
        assert "al_final" in {t.name for t in catalogo.tables}
        assert _avisos(catalogo)

    def test_comentarios_nuevos_tambien_cuentan(self):
        texto = _escribir(_dificil()).replace(
            "Table public.eventos {", "// revisado\nTable public.eventos {", 1
        )
        assert _avisos(_leer(texto))


class TestBloqueDanado:
    """Un bloque que no se puede leer no detiene la lectura: se avisa y las tablas
    salen del DBML."""

    def test_base64_roto(self):
        texto = _con_bloque(_escribir(_dificil()), b"no es zlib")
        catalogo = _leer(texto)
        avisos = _avisos(catalogo)
        assert "no se pudo leer" in avisos[0].message
        assert {t.name for t in catalogo.tables} >= {"clientes", "eventos"}

    def test_json_que_no_cumple_el_contrato(self):
        texto = _con_bloque(
            _escribir(_dificil()), zlib.compress(b'{"schema_version": "otra"}')
        )
        avisos = _avisos(_leer(texto))
        assert "no se pudo leer" in avisos[0].message

    def test_bomba_de_descompresion(self, monkeypatch):
        """Un bloque que descomprimido pasa el límite no se descomprime entero."""
        from scavengr.core import embedded_catalog

        monkeypatch.setattr(embedded_catalog, "MAX_BYTES", 1000)
        texto = _con_bloque(_escribir(_dificil()), zlib.compress(b"0" * 10_000_000))
        avisos = _avisos(_leer(texto))
        assert "supera" in avisos[0].message

    def test_sin_datos(self):
        texto = _escribir(_dificil())
        texto = texto[: texto.index(MARCA)] + MARCA + "0" * 64 + "\n"
        assert _avisos(_leer(texto))


EXTERNO = """\
Project tienda {
  database_type: 'PostgreSQL'
  note: 'Diagrama de la tienda'
}

Enum public.estado {
  nuevo
  pagado
}

Table public.clientes [headercolor: #3498DB, note: 'Clientes'] {
  id int [pk, increment]
  email varchar(255) [not null, unique, note: 'Correo']
  estado public.estado [default: 'nuevo']
  saldo decimal(12,2) [default: 0]
  activo bool [default: true]
  creado timestamp [default: `now()`]
  baja date [default: null]
  apodo text [default: 'O\\'Neil']
}

Table ventas.pedidos {
  id int [not null]
  linea int [not null]
  cliente_id int [ref: > public.clientes.id]
  total decimal(12,2)

  indexes {
    (linea, id) [pk, name: 'pk_pedidos']
    (cliente_id, `lower(total::text)`) [type: hash, unique, name: 'ix', note: 'x']
  }
}

Table ventas.items {
  pedido_id int
  linea int
  producto int
}

Table productos {
  id int [pk]
}

Ref fk_items {
  ventas.items.(linea, pedido_id) > ventas.pedidos.(linea, id) [delete: cascade]
}
Ref: productos.id < ventas.items.producto
Ref: ventas.pedidos.total <> productos.id

TableGroup tienda {
  public.clientes
  ventas.pedidos
}

Note libre {
  'Un apunte'
}
"""


def _tabla_de(catalogo, nombre):
    return next(t for t in catalogo.tables if f"{t.schema_name}.{t.name}" == nombre)


class TestDBMLExterno:
    """Un DBML sin el catálogo de Scavengr: lo que dice el DBML y nada inventado."""

    def test_origen(self):
        catalogo = _leer(EXTERNO)
        assert catalogo.source.engine == "postgresql"
        assert catalogo.source.database is None
        assert catalogo.source.server_version is None
        assert catalogo.extracted_at is None

    @pytest.mark.parametrize(
        "declarado, motor",
        [
            ("PostgreSQL", "postgresql"),
            ("postgres", "postgresql"),
            ("MySQL", "mysql"),
            ("MariaDB", "mysql"),
            ("SQL Server", "mssql"),
            ("mssql", "mssql"),
            ("Oracle", None),
        ],
    )
    def test_motor_declarado(self, declarado, motor):
        texto = EXTERNO.replace("'PostgreSQL'", f"'{declarado}'")
        assert _leer(texto).source.engine == motor

    def test_sin_motor_declarado(self):
        texto = EXTERNO.replace("  database_type: 'PostgreSQL'\n", "")
        catalogo = _leer(texto)
        assert catalogo.source.engine is None
        assert "motor" in _avisos(catalogo)[0].message

    def test_motor_que_scavengr_no_escanea_se_avisa(self):
        texto = EXTERNO.replace("'PostgreSQL'", "'Oracle'")
        assert "Oracle" in _avisos(_leer(texto))[0].message

    def test_aviso_de_origen(self):
        aviso = _avisos(_leer(EXTERNO))[0]
        assert "viene de un DBML" in aviso.message
        assert "base" in aviso.message
        assert "fecha de extracción" in aviso.message

    def test_columnas(self):
        clientes = _tabla_de(_leer(EXTERNO), "public.clientes")
        assert [(c.name, c.position, c.type) for c in clientes.columns] == [
            ("id", 1, "int"),
            ("email", 2, "varchar(255)"),
            ("estado", 3, "public.estado"),
            ("saldo", 4, "decimal(12,2)"),
            ("activo", 5, "bool"),
            ("creado", 6, "timestamp"),
            ("baja", 7, "date"),
            ("apodo", 8, "text"),
        ]
        assert clientes.comment == "Clientes"
        assert clientes.columns[1].comment == "Correo"
        assert clientes.kind == "table"

    def test_nulos(self):
        """Una columna de la PK no admite NULL aunque el DBML no lo diga."""
        clientes = _tabla_de(_leer(EXTERNO), "public.clientes")
        assert [c.nullable for c in clientes.columns[:3]] == [False, False, True]

    def test_valores_por_defecto_como_texto_sql(self):
        clientes = _tabla_de(_leer(EXTERNO), "public.clientes")
        assert [c.default for c in clientes.columns] == [
            None,
            None,
            "'nuevo'",
            "0",
            "true",
            "now()",
            None,
            "'O''Neil'",
        ]

    def test_pk_en_la_columna(self):
        clientes = _tabla_de(_leer(EXTERNO), "public.clientes")
        assert clientes.primary_key is not None
        assert (clientes.primary_key.name, clientes.primary_key.columns) == (
            None,
            ["id"],
        )

    def test_pk_en_indexes_con_nombre_y_orden(self):
        pedidos = _tabla_de(_leer(EXTERNO), "ventas.pedidos")
        assert pedidos.primary_key is not None
        assert (pedidos.primary_key.name, pedidos.primary_key.columns) == (
            "pk_pedidos",
            ["linea", "id"],
        )
        assert [c.nullable for c in pedidos.columns[:2]] == [False, False]

    def test_unique_de_columna(self):
        clientes = _tabla_de(_leer(EXTERNO), "public.clientes")
        assert [(u.name, u.columns) for u in clientes.unique_constraints] == [
            (None, ["email"])
        ]

    def test_indices(self):
        pedidos = _tabla_de(_leer(EXTERNO), "ventas.pedidos")
        assert len(pedidos.indexes) == 1
        indice = pedidos.indexes[0]
        assert (indice.name, indice.unique, indice.method) == ("ix", True, "hash")
        assert [(e.column, e.expression) for e in indice.elements] == [
            ("cliente_id", None),
            (None, "lower(total::text)"),
        ]

    def test_fk_en_linea(self):
        pedidos = _tabla_de(_leer(EXTERNO), "ventas.pedidos")
        assert [
            (f.name, f.columns, f.referred_schema, f.referred_table, f.referred_columns)
            for f in pedidos.foreign_keys
        ] == [(None, ["cliente_id"], "public", "clientes", ["id"])]

    def test_fk_compuesta_conserva_el_orden(self):
        items = _tabla_de(_leer(EXTERNO), "ventas.items")
        fk = next(f for f in items.foreign_keys if f.name == "fk_items")
        assert fk.columns == ["linea", "pedido_id"]
        assert (fk.referred_table, fk.referred_columns) == ("pedidos", ["linea", "id"])

    def test_fk_al_reves(self):
        """``a < b`` es una FK de b hacia a."""
        items = _tabla_de(_leer(EXTERNO), "ventas.items")
        fk = next(f for f in items.foreign_keys if f.name is None)
        assert (fk.columns, fk.referred_schema, fk.referred_table) == (
            ["producto"],
            "public",
            "productos",
        )
        assert _tabla_de(_leer(EXTERNO), "public.productos").foreign_keys == []

    def test_tabla_sin_esquema_va_en_public(self):
        assert _tabla_de(_leer(EXTERNO), "public.productos")

    def test_uno_a_uno_es_fk_del_primer_extremo(self):
        texto = EXTERNO.replace(
            "Ref: productos.id < ventas.items.producto",
            "Ref: ventas.items.producto - productos.id",
        )
        items = _tabla_de(_leer(texto), "ventas.items")
        assert ["producto"] in [f.columns for f in items.foreign_keys]

    @pytest.mark.parametrize(
        "esperado",
        [
            "muchos a muchos",
            "ventas.pedidos.total <> public.productos.id",
            "delete: cascade",
            "enum public.estado",
            "TableGroup tienda",
            "nota libre",
            "increment",
            "nota del índice ix",
        ],
    )
    def test_lo_que_el_catalogo_no_representa_se_avisa(self, esperado):
        mensajes = " ".join(w.message for w in _avisos(_leer(EXTERNO)))
        objetos = " ".join(o for w in _avisos(_leer(EXTERNO)) for o in w.objects)
        assert esperado in mensajes + " " + objetos

    def test_un_dbml_sin_nada_que_perder_solo_avisa_el_origen(self):
        texto = "Table public.t {\n  id int [pk]\n}\n"
        avisos = _avisos(_leer(texto))
        assert len(avisos) == 1
        assert "viene de un DBML" in avisos[0].message

    def test_el_dbml_de_la_0_0_5_se_lee(self):
        """Los DBML dorados sin el bloque son como los que escribía la 0.0.5."""
        for ruta in DORADOS:
            catalogo = _dorado(ruta)
            leido = _leer(_escribir(catalogo, embed_catalog=False))
            assert [(t.schema_name, t.name) for t in leido.tables] == [
                (t.schema_name, t.name) for t in catalogo.tables if t.columns
            ]
            assert leido.source.engine == catalogo.source.engine

    def test_generador_es_esta_version(self):
        import scavengr

        assert _leer(EXTERNO).generator.version == scavengr.__version__


class TestDBMLInvalido:
    def test_error_con_linea_y_columna(self):
        from scavengr.utils.exceptions import InvalidDBML

        texto = "Table public.t {\n  id int [pk\n}\n"
        with pytest.raises(InvalidDBML) as error:
            _leer(texto)
        mensaje = str(error.value)
        # pydbml lo detecta al llegar a la llave de cierre
        assert "línea 3" in mensaje
        assert "columna" in mensaje
        assert "scavengr validate" in mensaje

    def test_referencia_a_tabla_que_no_existe(self):
        from scavengr.utils.exceptions import InvalidDBML

        texto = "Table public.t {\n  id int [ref: > public.nada.id]\n}\n"
        with pytest.raises(InvalidDBML, match="scavengr validate"):
            _leer(texto)

    def test_tabla_repetida(self):
        from scavengr.utils.exceptions import InvalidDBML

        texto = "Table public.t {\n  id int\n}\nTable public.t {\n  id int\n}\n"
        with pytest.raises(InvalidDBML):
            _leer(texto)

    def test_vacio(self):
        from scavengr.utils.exceptions import InvalidDBML

        with pytest.raises(InvalidDBML, match="vacío"):
            _leer("  \n")


class TestArchivo:
    def test_lee_un_archivo(self, tmp_path):
        from scavengr.infrastructure.parsers import read_dbml_file

        ruta = tmp_path / "e.dbml"
        ruta.write_text(_escribir(_dificil()), encoding="utf-8")
        assert read_dbml_file(str(ruta)) == _dificil()

    def test_archivo_que_no_existe(self, tmp_path):
        from scavengr.infrastructure.parsers import read_dbml_file
        from scavengr.utils.exceptions import FileNotFoundError as NoExiste

        with pytest.raises(NoExiste):
            read_dbml_file(str(tmp_path / "nada.dbml"))

    def test_archivo_que_no_es_utf8(self, tmp_path):
        from scavengr.infrastructure.parsers import read_dbml_file
        from scavengr.utils.exceptions import InvalidDBML

        ruta = tmp_path / "e.dbml"
        ruta.write_bytes(b"Table t {\n  nombre\xff int\n}\n")
        with pytest.raises(InvalidDBML, match="UTF-8"):
            read_dbml_file(str(ruta))


class TestEscritorConOrigenDesconocido:
    """Un catálogo leído de un DBML externo se puede volver a escribir."""

    def test_sin_motor_ni_base(self):
        catalogo = _leer(EXTERNO.replace("  database_type: 'PostgreSQL'\n", ""))
        texto = _escribir(catalogo)
        assert "  database_type:" not in texto
        assert "# Base de Datos" in texto
        assert _leer(texto) == catalogo
