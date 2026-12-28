"""Conceptos etiquetados del benchmark de clasificación (la fuente del CSV).

Cada concepto es un tipo de contenido de columna con su categoría, que fija el nivel
según el protocolo de ``tests/benchmark/README.md``. Las formas son los nombres con que
ese contenido aparece en bases reales (palabras separadas por espacios; el generador
las escribe en snake_case, camelCase, PascalCase, MAYÚSCULAS, con prefijo de tabla,
juntas o con tildes). Todo es sintético: ningún nombre sale de una base real.

``contexto="tabla"`` marca los conceptos cuyo nombre de columna, solo, no basta para
etiquetarlos (``nombre`` en ``productos`` no es de una persona). ``literales`` son
nombres que entran tal cual (``tabla:nombre`` fija la tabla); los 65 del benchmark de
la auditoría (C5) están aquí. Una forma también puede fijar su tabla con
``tabla:forma``.
"""

from __future__ import annotations

from dataclasses import dataclass

# Nivel de cada categoría (protocolo, sección "Niveles").
NIVEL = {
    "sensible": "CRÍTICO",
    "pago": "CRÍTICO",
    "credencial": "ALTO",
    "financiero": "ALTO",
    "personal": "ALTO",
    "indirecto": "MEDIO",
    "publico": "MEDIO",
    "comercial": "MEDIO",
    "ninguna": "BAJO",
}

# Tablas donde aparece cada familia de conceptos: (español, inglés).
TABLAS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "persona": (
        ("clientes", "empleados", "pacientes", "estudiantes", "contactos", "afiliados"),
        ("customers", "employees", "patients", "students", "contacts", "members"),
    ),
    "salud": (
        ("pacientes", "historias_clinicas", "citas_medicas", "afiliados", "consultas"),
        ("patients", "medical_records", "appointments", "claims"),
    ),
    "empleado": (
        ("empleados", "nomina", "hojas_vida", "candidatos"),
        ("employees", "payroll", "candidates", "staff"),
    ),
    "usuario": (
        ("usuarios", "cuentas_usuario", "sesiones", "credenciales"),
        ("users", "accounts", "sessions", "credentials"),
    ),
    "integracion": (
        ("integraciones", "configuracion_api", "webhooks", "conectores"),
        ("integrations", "api_clients", "webhooks", "connectors"),
    ),
    "pago": (
        ("pagos", "tarjetas", "transacciones", "medios_pago"),
        ("payments", "cards", "transactions", "payment_methods"),
    ),
    "finanzas": (
        ("cuentas_bancarias", "creditos", "solicitudes_credito", "clientes"),
        ("bank_accounts", "loans", "credit_applications", "customers"),
    ),
    "rastreo": (
        ("visitas", "dispositivos", "eventos_app", "entregas", "accesos"),
        ("visits", "devices", "app_events", "deliveries", "access_logs"),
    ),
    "vehiculo": (
        ("vehiculos", "parqueadero", "multas", "conductores"),
        ("vehicles", "parking", "drivers"),
    ),
    "negocio": (
        ("productos", "pedidos", "facturas", "detalle_pedido", "inventario"),
        ("products", "orders", "invoices", "order_items", "inventory"),
    ),
    "costos": (
        ("productos", "listas_precio", "compras", "cotizaciones"),
        ("products", "price_lists", "purchases", "quotes"),
    ),
    "entidad": (
        ("productos", "categorias", "ciudades", "departamentos", "bodegas", "marcas"),
        ("products", "categories", "cities", "countries", "warehouses", "brands"),
    ),
    "sede": (
        ("sucursales", "bodegas", "tiendas", "sedes"),
        ("stores", "warehouses", "branches", "sites"),
    ),
    "empresa": (
        ("empresas", "proveedores_juridicos", "companias"),
        ("companies", "organizations"),
    ),
    "sistema": (
        ("auditoria", "archivos", "configuracion", "tareas", "servidores"),
        ("audit_log", "files", "settings", "jobs", "servers"),
    ),
    "contable": (
        ("asientos_contables", "plan_cuentas", "comprobantes", "movimientos"),
        ("journal_entries", "ledger", "vouchers"),
    ),
    "producto": (("productos", "catalogo_productos"), ("products", "product_catalog")),
    "mascota": (("mascotas", "historias_veterinarias"), ("pets",)),
    "taller": (("ordenes_taller", "vehiculos_servicio"), ("repair_orders",)),
    "acciones": (("acciones", "indicadores_bursatiles"), ("stocks",)),
    "sostenibilidad": (("indicadores_ambientales", "productos"), ("sustainability",)),
    "contenido": (("libros", "peliculas", "canciones"), ("books", "movies", "songs")),
    "reportes": (
        ("reportes_demograficos", "estadisticas_clientes", "indicadores"),
        ("demographics_report", "customer_stats"),
    ),
    "flota": (("vehiculos", "flota", "mantenimientos"), ("vehicles", "fleet")),
}


@dataclass(frozen=True)
class Concepto:
    id: str
    categoria: str
    es: tuple[str, ...] = ()
    en: tuple[str, ...] = ()
    tablas: str = "persona"
    tipo: str = "varchar(100)"
    contexto: str = "nombre"
    literales: tuple[str, ...] = ()
    nota: str = ""

    @property
    def nivel(self) -> str:
        return NIVEL[self.categoria]


def C(
    id: str,
    categoria: str,
    es: list[str] | None = None,
    en: list[str] | None = None,
    **kw: str | tuple[str, ...],
) -> Concepto:
    return Concepto(id, categoria, tuple(es or ()), tuple(en or ()), **kw)


# fmt: off
CONCEPTOS: list[Concepto] = [
    # ---------------------------------------------------------------- CRÍTICO
    # Datos sensibles (Ley 1581 de 2012, art. 5; RGPD art. 9): salud
    C("diagnostico", "sensible", ["diagnostico", "diagnostico principal", "dx", "codigo cie10", "cie10 diagnostico"], ["diagnosis", "diagnosis code", "icd10 code"], tablas="salud", literales=("diagnostico",)),
    C("enfermedad", "sensible", ["enfermedad", "enfermedad cronica", "patologia", "condicion medica", "antecedentes medicos"], ["disease", "medical condition", "chronic condition", "medical history"], tablas="salud"),
    C("historia_clinica", "sensible", ["historia clinica", "numero historia clinica", "nro historia clinica", "hc"], ["medical record number", "mrn", "health record"], tablas="salud"),
    C("medicamento", "sensible", ["medicamento", "medicacion actual", "formula medica", "tratamiento"], ["medication", "prescription", "treatment"], tablas="salud"),
    C("alergias", "sensible", ["alergias", "alergia medicamento"], ["allergies", "drug allergy"], tablas="salud"),
    C("discapacidad", "sensible", ["discapacidad", "tipo discapacidad", "condicion discapacidad", "porcentaje discapacidad"], ["disability", "disability type"], tablas="persona", literales=("discapacidad",)),
    C("eps", "sensible", ["eps", "eps afiliacion", "entidad promotora salud", "aseguradora salud"], ["health insurer", "health plan"], tablas="salud", literales=("eps",), nota="la afiliación a salud revela datos de salud"),
    C("tipo_sangre", "sensible", ["tipo sangre", "grupo sanguineo", "factor rh", "rh"], ["blood type", "blood group"], tablas="salud", literales=("tipo_sangre", "grupo_sanguineo")),
    C("embarazo", "sensible", ["embarazo", "esta embarazada", "semanas gestacion", "fecha probable parto"], ["pregnancy", "is pregnant", "gestational weeks"], tablas="salud"),
    C("incapacidad", "sensible", ["incapacidad medica", "dias incapacidad", "licencia medica"], ["sick leave", "medical leave days"], tablas="empleado"),
    C("salud_mental", "sensible", ["salud mental", "diagnostico psiquiatrico", "evaluacion psicologica"], ["mental health", "psychiatric diagnosis"], tablas="salud"),
    C("vih", "sensible", ["vih", "estado vih", "resultado vih"], ["hiv status"], tablas="salud"),
    C("vacunacion", "sensible", ["esquema vacunacion", "vacuna covid", "estado vacunacion"], ["vaccination status", "covid vaccine"], tablas="salud"),
    C("resultado_lab", "sensible", ["resultado laboratorio", "resultado examen", "examen medico"], ["lab result", "test result"], tablas="salud"),
    C("cirugias", "sensible", ["cirugias previas", "procedimiento quirurgico"], ["previous surgeries", "surgical procedure"], tablas="salud"),
    # biométricos y genéticos
    C("huella", "sensible", ["huella", "huella dactilar", "plantilla huella", "template huella"], ["fingerprint", "fingerprint template"], tablas="persona", tipo="varbinary(max)", literales=("huella",)),
    C("rostro", "sensible", ["rostro", "plantilla facial", "reconocimiento facial", "biometria facial", "vector facial"], ["face template", "face embedding", "facial recognition"], tablas="persona", tipo="varbinary(max)"),
    C("iris", "sensible", ["iris", "plantilla iris"], ["iris scan", "iris template"], tablas="persona", tipo="varbinary(max)"),
    C("voz", "sensible", ["huella voz", "biometria voz"], ["voiceprint", "voice biometric"], tablas="persona", tipo="varbinary(max)"),
    C("biometrico", "sensible", ["biometrico", "dato biometrico", "biometria"], ["biometric", "biometric data"], tablas="persona", tipo="varbinary(max)"),
    C("adn", "sensible", ["adn", "perfil genetico", "resultado genetico"], ["dna", "genetic profile", "genetic test"], tablas="salud"),
    # origen, política, religión, sindicatos, vida sexual
    C("etnia", "sensible", ["etnia", "grupo etnico", "pertenencia etnica", "autorreconocimiento etnico", "raza", "origen racial"], ["ethnicity", "race", "ethnic group"], tablas="persona"),
    C("pueblo_indigena", "sensible", ["pueblo indigena", "resguardo indigena", "comunidad indigena"], ["indigenous community"], tablas="persona"),
    C("politica", "sensible", ["partido politico", "afiliacion politica", "orientacion politica", "ideologia politica"], ["political party", "political affiliation"], tablas="persona"),
    C("religion", "sensible", ["religion", "credo", "creencia religiosa", "confesion religiosa"], ["religion", "religious affiliation", "faith"], tablas="persona", literales=("religion",)),
    C("sindicato", "sensible", ["afiliacion sindical", "sindicato", "es sindicalizado"], ["union membership", "trade union"], tablas="empleado"),
    C("orientacion_sexual", "sensible", ["orientacion sexual", "vida sexual"], ["sexual orientation"], tablas="persona"),
    C("identidad_genero", "sensible", ["identidad genero", "identidad de genero"], ["gender identity"], tablas="persona"),
    C("victima", "sensible", ["victima conflicto", "condicion victima", "registro unico victimas"], ["conflict victim"], tablas="persona", nota="dato que puede generar discriminación (Ley 1581, art. 5)"),
    # Tarjetas de pago (PCI DSS)
    C("numero_tarjeta", "pago", ["numero tarjeta", "tarjeta credito", "tarjeta debito", "nro tarjeta", "num tarjeta", "pan", "pan tarjeta"], ["card number", "credit card", "credit card number", "cc number", "pan"], tablas="pago", tipo="varchar(19)", literales=("tarjeta_credito", "numero_tarjeta", "pan")),
    C("cvv", "pago", ["cvv", "cvv2", "cvc", "codigo seguridad tarjeta", "codigo verificacion tarjeta"], ["cvv", "cvc", "card security code", "card verification value"], tablas="pago", tipo="char(4)", literales=("cvv",)),
    C("vencimiento_tarjeta", "pago", ["fecha vencimiento tarjeta", "vencimiento tarjeta", "mes vencimiento tarjeta"], ["card expiry", "card expiration date", "expiry month"], tablas="pago", tipo="char(5)"),
    C("titular_tarjeta", "pago", ["nombre titular tarjeta", "titular tarjeta"], ["cardholder name", "card holder"], tablas="pago"),
    C("pin_tarjeta", "pago", ["pin tarjeta", "bloque pin", "pin block"], ["card pin", "pin block"], tablas="pago", tipo="char(16)"),
    C("banda_magnetica", "pago", ["banda magnetica", "datos pista", "track2"], ["magnetic stripe", "track data", "track2 data"], tablas="pago"),
    # ------------------------------------------------------------------ ALTO
    # Identificación (Ley 1581, art. 3, lit. c)
    C("cedula", "personal", ["cedula", "cedula ciudadania", "num cedula", "nro cedula", "numero cedula"], [], tipo="varchar(20)", literales=("cedula",)),
    C("documento", "personal", ["numero documento", "nro documento", "num documento", "documento identidad", "doc identidad", "num doc", "documento"], ["document number", "id number", "national id", "identity document"], tipo="varchar(20)", literales=("numero_documento", "num_documento", "NumeroDocumento")),
    C("identificacion", "personal", ["identificacion", "nro identificacion", "numero identificacion", "num identificacion"], ["identification number"], tipo="varchar(20)", literales=("nro_identificacion",)),
    C("pasaporte", "personal", ["pasaporte", "numero pasaporte", "nro pasaporte"], ["passport", "passport number"], tipo="varchar(20)"),
    C("nit_persona", "personal", ["nit", "nit cliente", "nit persona natural"], ["tax id"], tablas="finanzas", tipo="varchar(15)", literales=("clientes:nit",), nota="en clientes el NIT puede ser de una persona natural"),
    C("rut", "personal", ["rut", "rut persona"], [], tipo="varchar(12)"),
    C("dni", "personal", ["dni", "numero dni"], ["dni"], tipo="varchar(12)"),
    C("curp", "personal", ["curp"], [], tipo="char(18)"),
    C("ssn", "personal", [], ["ssn", "social security number"], tipo="char(11)"),
    C("licencia_conduccion", "personal", ["licencia conduccion", "numero licencia conduccion", "pase conduccion"], ["driver license", "drivers license number"], tablas="vehiculo", tipo="varchar(20)"),
    C("tarjeta_identidad", "personal", ["tarjeta identidad", "numero tarjeta identidad"], [], tipo="varchar(20)", nota="documento de menores en Colombia; no es una tarjeta de pago"),
    C("tarjeta_profesional", "personal", ["tarjeta profesional", "numero tarjeta profesional", "matricula profesional"], ["professional license number"], tablas="empleado", tipo="varchar(20)", nota="identificador de la persona; no es una tarjeta de pago"),
    # nombres
    C("nombre_persona", "personal", ["nombre", "nombres", "primer nombre", "segundo nombre", "nombre completo", "clientes:nombre cliente", "pacientes:nombre paciente", "empleados:nombre empleado"], ["first name", "full name", "given name", "customers:customer name", "patients:patient name"], literales=("nombre", "nombres", "NombreCompleto")),
    C("apellido", "personal", ["apellido", "apellidos", "primer apellido", "segundo apellido"], ["last name", "surname", "family name"], literales=("apellido", "primer_apellido")),
    C("nombre_contacto", "personal", ["nombre contacto", "persona contacto", "contacto emergencia", "nombre acudiente", "acudiente"], ["contact name", "emergency contact"]),
    C("familia", "personal", ["conyuge", "nombre conyuge", "nombre madre", "nombre padre", "parentesco", "familiar"], ["spouse name", "mother name", "next of kin"]),
    # contacto
    C("email", "personal", ["email", "correo", "correo electronico", "email personal", "e mail", "mail"], ["email", "email address", "e mail", "personal email"], tipo="varchar(255)", literales=("email", "correo", "correo_electronico", "CorreoElectronico")),
    C("telefono", "personal", ["telefono", "tel", "telefono fijo", "telefono contacto", "num telefono", "telefono residencia"], ["phone", "phone number", "home phone", "telephone"], tipo="varchar(20)", literales=("telefono",)),
    C("celular", "personal", ["celular", "cel", "movil", "telefono movil", "whatsapp", "numero celular"], ["mobile", "mobile phone", "cell phone", "cellphone"], tipo="varchar(20)", literales=("celular", "movil")),
    C("direccion", "personal", ["direccion", "dir", "direccion residencia", "direccion domicilio", "domicilio", "direccion correspondencia"], ["address", "home address", "street address", "mailing address"], tipo="varchar(255)", literales=("direccion", "direccion_residencia")),
    # nacimiento, imagen, firma
    C("nacimiento", "personal", ["fecha nacimiento", "fec nac", "fecha nac", "f nacimiento", "lugar nacimiento"], ["birthdate", "birth date", "date of birth", "dob"], tipo="date", literales=("fecha_nacimiento", "FechaNacimiento", "fec_nac")),
    C("foto", "personal", ["foto", "fotografia", "foto perfil", "imagen perfil", "foto documento"], ["photo", "profile picture", "avatar", "selfie"], tipo="varbinary(max)", literales=("foto",)),
    C("firma", "personal", ["firma", "firma digitalizada", "imagen firma"], ["signature", "signature image"], tipo="varbinary(max)"),
    C("antecedentes", "personal", ["antecedentes penales", "antecedentes judiciales", "certificado antecedentes"], ["criminal record", "background check"], tablas="empleado", nota="dato personal; no está entre los sensibles del art. 5 de la Ley 1581"),
    # credenciales (no son datos personales, pero abren el acceso)
    C("password", "credencial", ["password", "contrasena", "clave", "clave acceso", "pwd", "passwd", "password hash", "hash password", "hash contrasena"], ["password", "password hash", "passwd", "pwd"], tablas="usuario", tipo="varchar(255)", literales=("password", "password_hash", "PasswordHash")),
    C("token", "credencial", ["token", "token acceso", "token sesion", "token refresco", "token recuperacion"], ["access token", "refresh token", "auth token", "session token", "jwt", "bearer token"], tablas="usuario", tipo="varchar(512)", literales=("token",)),
    C("api_key", "credencial", ["api key", "llave api", "clave api", "secreto cliente"], ["api key", "apikey", "client secret", "secret key", "access key", "private key"], tablas="integracion", tipo="varchar(255)", literales=("api_key",)),
    C("secreto_otp", "credencial", ["semilla otp", "secreto otp", "codigo recuperacion"], ["otp secret", "totp secret", "mfa secret", "recovery codes"], tablas="usuario"),
    C("pin_usuario", "credencial", ["pin", "pin acceso"], ["pin code", "user pin"], tablas="usuario", tipo="char(6)"),
    C("respuesta_seguridad", "credencial", ["respuesta seguridad", "respuesta secreta"], ["security answer", "secret answer"], tablas="usuario"),
    # financiero de una persona (Ley 1266 de 2008, art. 3, lit. g)
    C("salario", "financiero", ["salario", "sueldo", "salario basico", "salario mensual", "asignacion basica"], ["salary", "base salary", "monthly salary", "wage"], tablas="empleado", tipo="decimal(14,2)", literales=("salario", "sueldo")),
    C("ingresos", "financiero", ["ingresos", "ingreso mensual", "ingresos mensuales", "otros ingresos"], ["income", "monthly income", "annual income"], tablas="finanzas", tipo="decimal(14,2)", literales=("solicitudes_credito:ingresos",)),
    C("cuenta_bancaria", "financiero", ["cuenta bancaria", "numero cuenta", "nro cuenta", "cuenta ahorros", "cuenta corriente", "numero cuenta bancaria"], ["bank account", "account number", "bank account number"], tablas="finanzas", tipo="varchar(30)", literales=("cuenta_bancaria", "numero_cuenta")),
    C("iban", "financiero", ["iban"], ["iban", "routing number"], tablas="finanzas", tipo="varchar(34)", literales=("iban",)),
    C("saldo", "financiero", ["saldo", "saldo disponible", "saldo cuenta", "saldo deuda"], ["balance", "account balance", "outstanding balance"], tablas="finanzas", tipo="decimal(14,2)"),
    C("patrimonio", "financiero", ["patrimonio", "patrimonio liquido", "activos personales"], ["net worth"], tablas="finanzas", tipo="decimal(16,2)"),
    C("credito_historial", "financiero", ["historial crediticio", "score crediticio", "puntaje credito", "calificacion riesgo", "reporte centrales riesgo"], ["credit score", "credit history", "credit rating"], tablas="finanzas"),
    C("deuda", "financiero", ["deuda total", "dias mora", "valor mora", "capacidad endeudamiento", "cupo credito"], ["total debt", "days past due", "credit limit"], tablas="finanzas", tipo="decimal(14,2)"),
    C("embargo", "financiero", ["embargo", "embargo salario", "valor embargo"], ["wage garnishment"], tablas="empleado", tipo="decimal(14,2)"),
    # ----------------------------------------------------------------- MEDIO
    # identificadores indirectos y datos que, juntos, identifican
    C("edad", "indirecto", ["edad", "edad anos", "rango edad"], ["age", "age range"], tipo="int", literales=("edad",)),
    C("sexo", "indirecto", ["sexo", "sexo biologico"], ["sex"], tipo="char(1)", literales=("sexo",)),
    C("genero", "indirecto", ["genero"], ["gender"], tipo="varchar(20)", literales=("genero",)),
    C("tipo_documento", "indirecto", ["tipo documento", "tipo doc", "tipo identificacion"], ["document type", "id type"], tipo="varchar(5)", literales=("tipo_documento",)),
    C("nacionalidad", "indirecto", ["nacionalidad", "pais nacimiento", "pais nacionalidad"], ["nationality", "country of birth", "citizenship"], tipo="varchar(60)"),
    C("ip", "indirecto", ["direccion ip", "ip", "ip cliente", "ip origen", "ip ultimo acceso"], ["ip address", "ip", "client ip", "remote addr", "last login ip"], tablas="rastreo", tipo="varchar(45)", literales=("ip_address", "direccion_ip")),
    C("mac", "indirecto", ["direccion mac"], ["mac address"], tablas="rastreo", tipo="varchar(17)"),
    C("dispositivo", "indirecto", ["id dispositivo", "identificador dispositivo", "imei"], ["device id", "advertising id", "imei"], tablas="rastreo"),
    C("user_agent", "indirecto", ["agente usuario", "navegador usuario"], ["user agent"], tablas="rastreo", tipo="varchar(512)"),
    C("cookie", "indirecto", ["id cookie", "cookie seguimiento"], ["cookie id", "tracking cookie"], tablas="rastreo"),
    C("geolocalizacion", "indirecto", ["latitud", "longitud", "coordenadas", "geolocalizacion", "ubicacion gps", "gps", "ubicacion actual"], ["latitude", "longitude", "geolocation", "gps location", "lat lng"], tablas="rastreo", tipo="decimal(9,6)", literales=("latitud", "geolocalizacion")),
    C("placa", "indirecto", ["placa", "placa vehiculo", "numero placa"], ["license plate", "plate number"], tablas="vehiculo", tipo="varchar(10)", literales=("placa",)),
    C("ocupacion", "indirecto", ["ocupacion", "cargo", "puesto", "puesto trabajo", "nivel cargo"], ["job title", "occupation", "position"], tablas="empleado"),
    C("usuario_login", "indirecto", ["usuario", "nombre usuario", "login", "alias"], ["username", "user name", "login", "nickname"], tablas="usuario", tipo="varchar(60)"),
    C("correo_laboral", "personal", ["email corporativo", "correo corporativo", "correo institucional"], ["work email", "corporate email"], tablas="empleado", tipo="varchar(255)", nota="suele llevar el nombre de la persona (nombre.apellido@empresa)"),
    C("contacto_laboral", "indirecto", ["telefono oficina", "extension", "extension telefonica"], ["office phone", "phone extension"], tablas="empleado"),
    C("escolaridad", "indirecto", ["nivel educativo", "escolaridad", "nivel academico", "titulo academico"], ["education level", "highest degree"], tablas="persona"),
    C("estrato", "indirecto", ["estrato", "estrato socioeconomico"], ["socioeconomic level"], tablas="persona", tipo="smallint"),
    C("ubicacion_residencia", "indirecto", ["barrio", "ciudad residencia", "codigo postal", "municipio residencia"], ["zip code", "postal code", "city of residence"], tablas="persona", tipo="varchar(60)"),
    C("hijos", "indirecto", ["numero hijos", "personas a cargo"], ["number of children", "dependents"], tablas="empleado", tipo="int"),
    C("fecha_ingreso", "indirecto", ["fecha ingreso empresa", "fecha contratacion", "antiguedad laboral"], ["hire date"], tablas="empleado", tipo="date"),
    # datos públicos (Decreto 1377 de 2013, art. 3, num. 2)
    C("estado_civil", "publico", ["estado civil"], ["marital status"], tipo="varchar(20)"),
    C("profesion", "publico", ["profesion", "oficio", "profesion u oficio"], ["profession"], tablas="persona"),
    # información comercial reservada
    C("costo", "comercial", ["precio compra", "costo unitario", "costo compra", "precio costo"], ["purchase price", "unit cost", "cost price"], tablas="costos", tipo="decimal(14,2)"),
    C("margen", "comercial", ["margen", "margen utilidad", "utilidad", "porcentaje margen"], ["margin", "profit margin", "markup"], tablas="costos", tipo="decimal(5,2)"),
    C("condiciones", "comercial", ["descuento especial", "condicion pago", "condiciones comerciales"], ["special discount", "payment terms"], tablas="costos"),
    # ------------------------------------------------------------------ BAJO
    # técnicos y de negocio, sin persona
    C("id_tecnico", "ninguna", ["id", "codigo", "id cliente", "id pedido", "consecutivo", "uuid"], ["id", "customer id", "order id", "uuid", "guid"], tablas="negocio", tipo="bigint", nota="clave técnica; el dato está en la tabla que referencia"),
    C("fechas_registro", "ninguna", ["fecha creacion", "fecha actualizacion", "fecha registro", "fecha modificacion", "fecha pedido", "fecha factura"], ["created at", "updated at", "deleted at", "order date", "invoice date"], tablas="negocio", tipo="timestamp", literales=("pedidos:fecha_pedido",)),
    C("estado", "ninguna", ["estado", "estado pedido", "estado factura", "activo", "habilitado", "eliminado"], ["status", "order status", "is active", "is deleted", "enabled"], tablas="negocio", tipo="varchar(20)", literales=("estado",)),
    C("cantidades", "ninguna", ["cantidad", "cantidad pedida", "unidades", "existencias"], ["quantity", "qty", "units", "stock level"], tablas="negocio", tipo="int", literales=("cantidad",)),
    C("valores", "ninguna", ["total", "subtotal", "valor total", "precio venta", "precio unitario", "valor iva", "impuesto"], ["total amount", "subtotal", "unit price", "sale price", "tax amount"], tablas="negocio", tipo="decimal(14,2)"),
    C("codigos_negocio", "ninguna", ["codigo producto", "referencia", "sku", "codigo barras", "numero factura", "numero pedido", "numero linea", "numero guia"], ["product code", "sku", "barcode", "invoice number", "order number", "line number", "tracking number"], tablas="negocio", tipo="varchar(30)", literales=("codigo_producto",)),
    C("textos_negocio", "ninguna", ["descripcion", "descripcion producto", "titulo", "categoria", "tipo", "color", "talla", "unidad medida", "moneda"], ["description", "title", "category", "type", "color", "size", "unit of measure", "currency"], tablas="negocio"),
    C("orden", "ninguna", ["orden", "posicion", "prioridad", "version", "nivel"], ["sort order", "position", "priority", "version"], tablas="sistema", tipo="int"),
    C("sistema", "ninguna", ["nombre archivo", "ruta archivo", "extension archivo", "tamano archivo", "hash archivo", "checksum", "nombre tabla", "nombre columna", "nombre servidor", "puerto"], ["file name", "file path", "file extension", "file size", "checksum", "table name", "column name", "host name", "port"], tablas="sistema"),
    C("ip_servidor", "ninguna", ["ip servidor", "direccion ip servidor"], ["server ip", "server address"], tablas="sistema", tipo="varchar(45)", nota="dirección de una máquina, no de una persona"),
    C("salud_sistema", "ninguna", ["salud servidor", "estado salud servicio"], ["health check", "server health", "health status"], tablas="sistema"),
    C("correo_sistema", "ninguna", ["servidor correo", "host correo", "puerto smtp"], ["mail server", "smtp host", "smtp port"], tablas="sistema"),
    C("conteos", "ninguna", ["conteo ips", "telefono empresa count", "numero intentos", "total visitas"], ["ips count", "retry count", "page views"], tablas="sistema", tipo="int", literales=("ips_count", "telefono_empresa_count")),
    C("idioma", "ninguna", ["idioma", "zona horaria", "formato fecha"], ["language", "locale", "time zone"], tablas="usuario", tipo="varchar(10)"),
    # nombres que contienen una palabra sensible pero no son de una persona
    C("nombre_entidad", "ninguna", ["productos:nombre producto", "categorias:nombre categoria", "ciudades:nombre ciudad", "bodegas:nombre bodega", "marcas:nombre marca", "marcas:nombre comercial", "planes:nombre plan", "campanas:nombre campana"], ["products:product name", "categories:category name", "cities:city name", "brands:brand name", "plans:plan name"], tablas="entidad"),
    C("datos_sede", "ninguna", ["bodegas:direccion bodega", "sucursales:direccion sucursal", "sucursales:telefono sucursal", "tiendas:telefono tienda", "tiendas:codigo postal tienda", "sucursales:email sucursal"], ["stores:store address", "warehouses:warehouse address", "stores:store phone", "branches:branch email"], tablas="sede"),
    C("datos_empresa", "ninguna", ["nit empresa", "razon social", "nombre empresa", "telefono empresa", "direccion empresa", "email empresa", "fecha constitucion"], ["company name", "legal name", "company phone", "company address"], tablas="empresa", nota="datos de una persona jurídica; la Ley 1581 protege a las personas naturales (art. 3, lit. c)"),
    C("documento_contable", "ninguna", ["documento soporte", "documento referencia", "tipo documento contable", "numero documento contable", "documento origen"], ["source document", "reference document"], tablas="contable", nota="documento contable, no de identidad"),
    C("cuenta_contable", "ninguna", ["cuenta contable", "numero cuenta contable", "codigo cuenta puc", "cuenta puc", "saldo contable"], ["ledger account", "gl account", "account code"], tablas="contable"),
    C("clave_negocio", "ninguna", ["clave producto", "clave unidad", "clave sat", "clave interna", "palabra clave"], ["product key", "keyword", "search keywords"], tablas="negocio", nota="clave como código o término de búsqueda, no como contraseña"),
    C("tokens_conteo", "ninguna", ["tokens usados", "token count", "cantidad tokens"], ["token count", "tokens used", "max tokens"], tablas="sistema", tipo="int", nota="tokens de un modelo de lenguaje"),
    C("pin_producto", "ninguna", ["pin code producto", "pin code", "pase cortesia"], ["pass through", "pin code product"], tablas="negocio", literales=("pin_code_producto", "pass_through")),
    C("genero_contenido", "ninguna", ["productos:genero producto", "canciones:genero musical", "libros:genero literario", "peliculas:genero pelicula"], ["songs:music genre", "movies:movie genre", "books:book genre"], tablas="contenido", literales=("productos:genero_producto",)),
    C("cargo_cobro", "ninguna", ["cargo envio", "cargo adicional", "cargo fijo", "cargo financiero"], ["shipping charge", "service charge", "late fee"], tablas="negocio", tipo="decimal(14,2)"),
    C("raza_mascota", "ninguna", ["raza mascota", "raza", "especie"], ["breed", "species", "dog breed"], tablas="mascota", contexto="tabla", nota="raza de un animal"),
    C("huella_carbono", "ninguna", ["huella carbono", "huella hidrica"], ["carbon footprint", "water footprint"], tablas="sostenibilidad", tipo="decimal(12,3)"),
    C("diagnostico_taller", "ninguna", ["diagnostico falla", "diagnostico vehiculo", "diagnostico tecnico"], ["fault diagnosis", "vehicle diagnosis"], tablas="taller"),
    C("eps_accion", "ninguna", ["eps accion", "utilidad por accion", "eps trimestral"], ["eps ratio", "earnings per share"], tablas="acciones", tipo="decimal(10,4)", nota="EPS como utilidad por acción"),
    C("edad_agregada", "ninguna", ["edad promedio", "promedio edad"], ["average age"], tablas="reportes", tipo="decimal(5,2)", nota="agregado de muchas personas, no de una"),
    C("foto_producto", "ninguna", ["foto producto", "imagen producto", "url imagen producto", "imagen banner"], ["product image", "product photo", "banner image"], tablas="producto"),
    C("origen_negocio", "ninguna", ["pais origen producto", "origen pedido", "canal origen"], ["country of origin", "order source"], tablas="negocio"),
    C("fe_abreviada", "ninguna", ["fe"], [], tablas="negocio", tipo="varchar(10)", literales=("fe",), nota="abreviatura sin significado personal (control de la auditoría)"),
    C("vencimiento_negocio", "ninguna", ["fecha vencimiento factura", "fecha vencimiento producto", "fecha vencimiento garantia"], ["invoice due date", "expiration date product", "warranty expiry"], tablas="negocio", tipo="date"),
    C("edad_vehiculo", "ninguna", ["edad vehiculo", "modelo vehiculo", "color vehiculo"], ["vehicle age", "vehicle model"], tablas="flota"),
    # nombres de columna que solo la tabla aclara
    C("nombre_en_entidad", "ninguna", ["nombre", "descripcion corta"], ["name", "display name"], tablas="entidad", contexto="tabla", nota="nombre de un producto, una ciudad o una marca"),
    C("direccion_en_sede", "ninguna", ["direccion", "telefono", "email", "codigo postal"], ["address", "phone", "email", "zip code"], tablas="sede", contexto="tabla", nota="contacto de una sede, no de una persona"),
    C("nit_en_empresa", "ninguna", ["nit", "nit dv"], ["tax id"], tablas="empresa", contexto="tabla", nota="NIT de una persona jurídica"),
    C("nombre_en_empresa", "ninguna", ["nombre", "telefono", "direccion"], ["name", "phone", "address"], tablas="empresa", contexto="tabla"),
    C("diagnostico_en_taller", "ninguna", ["diagnostico", "observaciones diagnostico"], ["diagnosis"], tablas="taller", contexto="tabla", nota="diagnóstico de un vehículo"),
    C("token_en_sistema", "ninguna", ["tokens", "total tokens"], ["tokens", "total tokens"], tablas="sistema", contexto="tabla", tipo="int"),
]
# fmt: on
