"""Lo que el laboratorio define de verdad (tests/lab/*.sql), para comparar con lo que extrae Scavengr.

Cada FK es (tabla origen, columnas origen, tabla destino, columnas destino), con esquema y
con las columnas en el orden de la restricción. Una FK compuesta es una sola entrada.
"""

FKS = {
    "postgres": {
        ("ventas.pedidos", ("cliente_id",), "public.clientes", ("id",)),
        ("ventas.items", ("pedido_id",), "ventas.pedidos", ("id",)),
        (
            "ventas.items_hist",
            ("pedido_id", "linea"),
            "ventas.items",
            ("pedido_id", "linea"),
        ),
        ("rrhh.empleados", ("cliente_codigo",), "rrhh.clientes", ("codigo",)),
    },
    "mssql": {
        ("ventas.pedidos", ("cliente_id",), "dbo.clientes", ("id",)),
        ("ventas.items", ("pedido_id",), "ventas.pedidos", ("id",)),
        (
            "ventas.items_hist",
            ("pedido_id", "linea"),
            "ventas.items",
            ("pedido_id", "linea"),
        ),
        ("rrhh.empleados", ("cliente_codigo",), "rrhh.clientes", ("codigo",)),
    },
    "mariadb": {
        ("scv.pedidos", ("cliente_id",), "scv.clientes", ("id",)),
        ("scv.items", ("pedido_id",), "scv.pedidos", ("id",)),
        ("scv.items_hist", ("pedido_id", "linea"), "scv.items", ("pedido_id", "linea")),
    },
}

# La FK compuesta de cada motor: (tabla origen, tabla destino)
COMPUESTA = {
    "postgres": ("ventas.items_hist", "ventas.items"),
    "mssql": ("ventas.items_hist", "ventas.items"),
    "mariadb": ("scv.items_hist", "scv.items"),
}

# PK de cada tabla que la tiene: tabla -> columnas en el orden de la restricción
PKS = {
    "postgres": {
        "public.clientes": ("id",),
        "ventas.pedidos": ("id",),
        "ventas.items": ("pedido_id", "linea"),
        "rrhh.clientes": ("codigo",),
        "rrhh.empleados": ("id",),
    },
    "mssql": {
        "dbo.clientes": ("id",),
        "ventas.pedidos": ("id",),
        "ventas.items": ("pedido_id", "linea"),
        "rrhh.clientes": ("codigo",),
        "rrhh.empleados": ("id",),
    },
    "mariadb": {
        "scv.clientes": ("id",),
        "scv.pedidos": ("id",),
        "scv.items": ("pedido_id", "linea"),
    },
}
