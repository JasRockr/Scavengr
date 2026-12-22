"""La fuente con SQLAlchemy Inspector contra el laboratorio (PR 1c).

Paridad con la 0.0.5: el catálogo de la fuente nueva es el mismo que arma ``extract``
con los escáneres viejos, salvo las mejoras conocidas, que se listan una por una en
:func:`_como_la_005`. Además: F1 (FK al esquema por defecto), F2 (sin secretos), F3
(defaults ocultos), F4 y F5 (M2: particiones, vistas y comentarios), F11 (``NULL`` de
MariaDB), F12 (UNIQUE de SQL Server) y la sesión de solo lectura (N15).
"""

import json
import logging

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager
from scavengr.infrastructure.source import create_engine_from_config, scan
from scavengr.utils.exceptions import ConnectionFailed

from .conftest import LAB
from .expected import FKS, PKS

pytestmark = pytest.mark.lab

CASOS = [(m, u) for m in ("postgres", "mariadb", "mssql") for u in ("lector", "admin")]
IDS = [f"{m}-{u}" for m, u in CASOS]
ESCRITURA = {
    "postgres": "UPDATE public.clientes SET id = id WHERE 1 = 0",
    "mariadb": "UPDATE clientes SET id = id WHERE 1 = 0",
}
# Lo que la 0.0.5 llama "no extraído" y la fuente nueva pone en el catálogo
_KIND_NO_EXTRAIDO = {"view": "view", "partitioned_table": "partitioned_table"}


def _config(lab_env_file, motor, usuario):
    return EnvConfigManager(str(lab_env_file(motor, usuario))).get_db_config()


def _scan(lab_env_file, motor, usuario):
    engine = create_engine_from_config(_config(lab_env_file, motor, usuario))
    try:
        return scan(engine)
    finally:
        engine.dispose()


def _tabla(catalog, nombre):
    esquema, tabla = nombre.split(".")
    return next(
        t for t in catalog.tables if t.schema_name == esquema and t.name == tabla
    )


def _como_la_005(catalog) -> dict:
    """El catálogo nuevo sin las mejoras de la fuente nueva, para compararlo con el de
    la 0.0.5. Cada línea es una diferencia conocida y documentada.
    """
    datos = catalog.model_dump(by_alias=True, mode="json")
    datos["source"]["server_version"] = None  # la 0.0.5 no la lee
    no_extraidos = list(datos["unextracted"])
    tablas = []
    for tabla in datos["tables"]:
        nombre = f"{tabla['schema']}.{tabla['name']}"
        # M2: la 0.0.5 lista vistas y tablas padre particionadas como no extraídas
        if tabla["kind"] in _KIND_NO_EXTRAIDO:
            no_extraidos.append(
                {"kind": _KIND_NO_EXTRAIDO[tabla["kind"]], "name": nombre}
            )
            if tabla["comment"]:
                no_extraidos.append({"kind": "comment", "name": nombre})
            no_extraidos += [
                {"kind": "comment", "name": f"{nombre}.{c['name']}"}
                for c in tabla["columns"]
                if c["comment"]
            ]
            continue
        # M2: la 0.0.5 no relaciona la partición con su tabla padre
        tabla["kind"], tabla["partition_of"] = "table", None
        # M2: la 0.0.5 lista los comentarios como no extraídos
        if tabla["comment"]:
            no_extraidos.append({"kind": "comment", "name": nombre})
            tabla["comment"] = None
        for columna in tabla["columns"]:
            if columna["comment"]:
                no_extraidos.append(
                    {"kind": "comment", "name": f"{nombre}.{columna['name']}"}
                )
                columna["comment"] = None
        # La 0.0.5 no lee el nombre de la PK ni las UNIQUE (salen como índice único)
        if tabla["primary_key"]:
            tabla["primary_key"]["name"] = None
        tabla["unique_constraints"] = []
        tablas.append(tabla)
    datos["tables"] = tablas
    datos["unextracted"] = no_extraidos
    return datos


def _normalizar(datos: dict) -> dict:
    """Lo que no se compara: fecha, versión y el orden de las listas sin orden propio;
    el aviso de no extraídos se compara por sus objetos (su texto cuenta otras cosas).
    """
    datos = json.loads(json.dumps(datos))
    datos["extracted_at"] = None
    datos["generator"]["version"] = None
    datos["tables"].sort(key=lambda t: (t["schema"], t["name"]))
    datos["unextracted"].sort(key=lambda u: (u["kind"], u["name"]))
    for aviso in datos["warnings"]:
        if aviso["code"] == "unextracted":
            aviso["message"] = None
            aviso["objects"] = sorted(aviso["objects"])
    datos["warnings"].sort(key=lambda w: w["code"])
    return datos


@pytest.mark.parametrize("motor, usuario", CASOS, ids=IDS)
def test_paridad_con_la_005(lab_env_file, tmp_path, motor, usuario):
    viejo = ExtractMetadata(_config(lab_env_file, motor, usuario)).execute(
        str(tmp_path / "v.dbml")
    )
    assert viejo.success, viejo.error_message
    esperado = viejo.catalog.model_dump(by_alias=True, mode="json")
    if motor == "mariadb":
        # F11: la 0.0.5 guarda el texto NULL de MariaDB como valor por defecto
        for tabla in esperado["tables"]:
            for columna in tabla["columns"]:
                if columna["default"] == "NULL":
                    columna["default"] = None
    nuevo = _scan(lab_env_file, motor, usuario).catalog
    resto_esperado = _normalizar(esperado)
    resto_nuevo = _normalizar(_como_la_005(nuevo))
    # El aviso de no extraídos cambia de objetos: se compara aparte
    avisos_nuevos = {w["code"]: w for w in resto_nuevo.pop("warnings")}
    avisos_viejos = {w["code"]: w for w in resto_esperado.pop("warnings")}
    assert resto_nuevo == resto_esperado
    assert set(avisos_nuevos) - {"unextracted"} == set(avisos_viejos) - {"unextracted"}
    for codigo in set(avisos_viejos) - {"unextracted"}:
        assert avisos_nuevos[codigo] == avisos_viejos[codigo]


@pytest.mark.parametrize("motor, usuario", CASOS, ids=IDS)
def test_pk_y_fk_del_laboratorio(lab_env_file, motor, usuario):
    # F1: referred_schema=None es el esquema por defecto, nunca el de la tabla
    catalog = _scan(lab_env_file, motor, usuario).catalog
    fks = {
        (
            f"{t.schema_name}.{t.name}",
            tuple(fk.columns),
            f"{fk.referred_schema}.{fk.referred_table}",
            tuple(fk.referred_columns),
        )
        for t in catalog.tables
        for fk in t.foreign_keys
    }
    pks = {
        f"{t.schema_name}.{t.name}": tuple(t.primary_key.columns)
        for t in catalog.tables
        if t.primary_key
    }
    assert fks == FKS[motor]
    assert pks == PKS[motor]


def test_postgresql_particiones_vistas_y_comentarios(lab_env_file):
    # F4 y F5 (M2)
    catalog = _scan(lab_env_file, "postgres", "lector").catalog
    eventos = _tabla(catalog, "public.eventos")
    particion = _tabla(catalog, "public.eventos_2026")
    vista = _tabla(catalog, "ventas.v_resumen")
    clientes = _tabla(catalog, "public.clientes")

    assert eventos.kind == "partitioned_table"
    assert [c.name for c in eventos.columns] == ["id", "fecha", "payload"]
    assert particion.kind == "partition"
    assert particion.partition_of == "public.eventos"
    assert vista.kind == "view"
    assert vista.columns
    assert clientes.comment == "Maestro de clientes"
    email = next(c for c in clientes.columns if c.name == "email")
    assert email.comment == "Correo de contacto"
    assert email.type == "character varying(255)"  # F9: el texto del motor
    no_extraidos = {(u.kind, u.name) for u in catalog.unextracted}
    assert ("comment", "public.clientes") not in no_extraidos
    assert ("view", "ventas.v_resumen") not in no_extraidos
    assert ("partitioned_table", "public.eventos") not in no_extraidos


def test_postgresql_indice_por_expresion(lab_env_file):
    # F6
    pedidos = _tabla(
        _scan(lab_env_file, "postgres", "lector").catalog, "ventas.pedidos"
    )
    indice = next(i for i in pedidos.indexes if i.name == "idx_ped_lower")
    assert [(e.column, e.expression) for e in indice.elements] == [
        (None, "lower(estado::text)")
    ]
    assert indice.method == "btree"


@pytest.mark.parametrize("motor", ["postgres", "mariadb", "mssql"])
def test_comentario_de_tabla_y_datos_del_servidor(lab_env_file, motor):
    catalog = _scan(lab_env_file, motor, "lector").catalog
    esquema = {"postgres": "public", "mariadb": "scv", "mssql": "dbo"}[motor]
    assert _tabla(catalog, f"{esquema}.clientes").comment == "Maestro de clientes"
    assert catalog.source.server_version
    assert catalog.source.database == "scv"


def test_postgresql_nombres_de_pk_y_unique(lab_env_file):
    clientes = _tabla(
        _scan(lab_env_file, "postgres", "lector").catalog, "public.clientes"
    )
    assert clientes.primary_key.name == "clientes_pkey"
    assert [(u.name, u.columns) for u in clientes.unique_constraints] == [
        ("clientes_email_key", ["email"])
    ]


def test_mssql_unique_y_defaults_ocultos(lab_env_file):
    # F12: Inspector no implementa get_unique_constraints en SQL Server
    # F3: sin VIEW DEFINITION, Inspector no avisa que faltan defaults
    catalog = _scan(lab_env_file, "mssql", "lector").catalog
    clientes = _tabla(catalog, "dbo.clientes")
    assert [u.columns for u in clientes.unique_constraints] == [["email"]]
    aviso = next(w for w in catalog.warnings if w.code == "hidden_defaults")
    assert aviso.objects == ["dbo.clientes.saldo", "ventas.pedidos.estado"]


def test_mariadb_sin_default_es_null(lab_env_file):
    # F11: MariaDB da el texto NULL; el catálogo, null
    catalog = _scan(lab_env_file, "mariadb", "lector").catalog
    nombre = next(
        c for c in _tabla(catalog, "scv.clientes").columns if c.name == "nombre"
    )
    estado = next(
        c for c in _tabla(catalog, "scv.pedidos").columns if c.name == "estado"
    )
    assert nombre.default is None
    assert estado.default == "'nuevo'"


@pytest.mark.parametrize("motor", list(ESCRITURA))
def test_la_sesion_rechaza_escribir_aunque_sea_el_admin(lab_env_file, motor):
    engine = create_engine_from_config(_config(lab_env_file, motor, "admin"))
    try:
        with engine.connect() as conn, pytest.raises(Exception) as error:
            conn.exec_driver_sql(ESCRITURA[motor])
    finally:
        engine.dispose()
    mensaje = str(error.value).lower()
    assert "read only" in mensaje or "read-only" in mensaje


@pytest.mark.parametrize("motor", list(ESCRITURA))
def test_scan_en_sesion_de_solo_lectura(lab_env_file, motor):
    result = _scan(lab_env_file, motor, "admin")
    assert result.read_only is True
    assert result.security_warnings == []


def test_mssql_avisa_si_el_usuario_puede_escribir(lab_env_file):
    admin = _scan(lab_env_file, "mssql", "admin")
    lector = _scan(lab_env_file, "mssql", "lector")
    assert admin.read_only is False
    assert len(admin.security_warnings) == 1
    assert "puede escribir" in admin.security_warnings[0]
    assert lector.security_warnings == []


@pytest.mark.parametrize("motor, usuario", CASOS, ids=IDS)
def test_la_contrasena_no_aparece(lab_env_file, caplog, motor, usuario):
    # F2: ni en la URL, ni en el engine, ni en los logs, ni en el catálogo
    contrasena = LAB[motor][usuario][1]
    caplog.set_level(logging.DEBUG)
    engine = create_engine_from_config(_config(lab_env_file, motor, usuario))
    try:
        catalog = scan(engine).catalog
        textos = [str(engine.url), repr(engine.url), repr(engine), caplog.text]
    finally:
        engine.dispose()
    if len(contrasena) >= 10:  # las del admin (x, root, postgres) son palabras comunes
        for texto in textos + [catalog.to_json()]:
            assert contrasena not in texto
    else:
        assert f":{contrasena}@" not in str(engine.url)


@pytest.mark.parametrize("motor", ["postgres", "mariadb", "mssql"])
def test_contrasena_incorrecta_es_connection_failed(lab_env_file, motor):
    config = _config(lab_env_file, motor, "lector")
    config["password"] = "Mal!;Clave=123456"
    engine = create_engine_from_config(config)
    try:
        with pytest.raises(ConnectionFailed) as error:
            scan(engine)
    finally:
        engine.dispose()
    assert "Mal!;Clave=123456" not in str(error.value)
