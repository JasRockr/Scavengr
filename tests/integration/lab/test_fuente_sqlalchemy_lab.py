"""La fuente con SQLAlchemy Inspector contra el laboratorio (PR 1c).

F1 (FK al esquema por defecto), F2 (sin secretos), F3 (defaults ocultos), F4 y F5 (M2:
particiones, vistas y comentarios), F11 (``NULL`` de MariaDB), F12 (UNIQUE de SQL
Server) y la sesión de solo lectura (N15). La paridad con la 0.0.5 la fijan, desde el
PR 1c2, los DBML dorados grabados con la 0.0.5 (``test_dbml_dorado_lab.py``) y los
catálogos dorados (``test_catalogo_lab.py``).
"""

import logging

import pytest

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


def _config(lab_env_file, motor, usuario):
    return EnvConfigManager(str(lab_env_file(motor, usuario))).get_db_config()


def _scan(lab_env_file, motor, usuario, progress=None):
    engine = create_engine_from_config(_config(lab_env_file, motor, usuario))
    try:
        return scan(engine, progress=progress)
    finally:
        engine.dispose()


def _tabla(catalog, nombre):
    esquema, tabla = nombre.split(".")
    return next(
        t for t in catalog.tables if t.schema_name == esquema and t.name == tabla
    )


@pytest.mark.parametrize("motor", ["postgres", "mariadb", "mssql"])
def test_scan_informa_cada_paso(lab_env_file, motor):
    """Los mismos pasos que mostraba la 0.0.5, para que la CLI los siga mostrando."""
    pasos: list[str] = []
    _scan(lab_env_file, motor, "lector", progress=pasos.append)
    assert pasos == [
        "Leyendo columnas…",
        "Leyendo llaves foráneas…",
        "Leyendo llaves primarias…",
        "Leyendo índices…",
        "Buscando lo que esta versión no extrae…",
    ]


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
