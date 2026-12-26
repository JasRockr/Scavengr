"""Caso de uso para validación de archivos DBML.

Este módulo implementa la lógica de aplicación para validar la sintaxis
y estructura de archivos DBML.

Examples:
    >>> from scavengr.application.validate import ValidateDBML  # doctest: +SKIP
    >>> use_case = ValidateDBML()  # doctest: +SKIP
    >>> result = use_case.execute("schema.dbml")  # doctest: +SKIP
    >>> print(result.is_valid)  # doctest: +SKIP
    True

Author: Json Rivera
"""

import logging
import os
from dataclasses import dataclass, field

from scavengr.application.catalog_input import is_catalog_path, output_warnings
from scavengr.catalog import read_catalog_file
from scavengr.core.catalog_entities import to_database_schema
from scavengr.core.entities import DatabaseSchema, Table
from scavengr.utils import input_limits
from scavengr.utils.exceptions import InputTooLarge, ScavengrError

logger = logging.getLogger(__name__)


def _qualified(table_name: str) -> str:
    """``schema.tabla``; sin esquema, ``public``, como lo resuelve DBML."""
    return table_name if "." in table_name else f"public.{table_name}"


@dataclass
class ValidationIssue:
    """Representa un problema encontrado durante la validación.

    Attributes:
        severity (str): ``error`` (el archivo no es DBML válido) o ``warning``.
        line (Optional[int]): Número de línea donde ocurre el problema.
        column (Optional[int]): Columna dentro de esa línea, si se conoce.
        message (str): Descripción del problema.
        context (Optional[str]): Contexto adicional del problema.
    """

    severity: str
    message: str
    line: int | None = None
    context: str | None = None
    column: int | None = None


@dataclass
class ValidationResult:
    """Resultado de la validación de un archivo DBML.

    Attributes:
        is_valid (bool): Indica si el archivo es válido.
        file_path (str): Ruta del archivo validado.
        schema (Optional[DatabaseSchema]): Esquema parseado si es válido.
        issues (List[ValidationIssue]): Lista de problemas encontrados.
        tables_count (int): Número de tablas encontradas.
        relationships_count (int): Número de relaciones encontradas.
    """

    is_valid: bool
    file_path: str
    schema: DatabaseSchema | None = None
    issues: list[ValidationIssue] = field(default_factory=list)
    tables_count: int = 0
    relationships_count: int = 0

    def has_errors(self) -> bool:
        """Verifica si hay errores en la validación.

        Returns:
            bool: True si hay errores, False en caso contrario.
        """
        return any(issue.severity == "error" for issue in self.issues)

    def has_warnings(self) -> bool:
        """Verifica si hay advertencias en la validación.

        Returns:
            bool: True si hay advertencias, False en caso contrario.
        """
        return any(issue.severity == "warning" for issue in self.issues)

    def get_errors(self) -> list[ValidationIssue]:
        """Obtiene solo los errores.

        Returns:
            List[ValidationIssue]: Lista de errores.
        """
        return [issue for issue in self.issues if issue.severity == "error"]

    def get_warnings(self) -> list[ValidationIssue]:
        """Obtiene solo las advertencias.

        Returns:
            List[ValidationIssue]: Lista de advertencias.
        """
        return [issue for issue in self.issues if issue.severity == "warning"]


class ValidateDBML:
    """Caso de uso para validar archivos DBML (y catálogos JSON, D5).

    Realiza validación de:
    1. Existencia del archivo
    2. Sintaxis DBML correcta
    3. Estructura de tablas y columnas
    4. Referencias entre tablas
    5. Integridad de relaciones

    Examples:
        >>> use_case = ValidateDBML()  # doctest: +SKIP
        >>> result = use_case.execute("schema.dbml")  # doctest: +SKIP
        >>> if result.is_valid:  # doctest: +SKIP
        ...     print(f"Válido: {result.tables_count} tablas")
        ... else:
        ...     for error in result.get_errors():
        ...         print(f"Error: {error.message}")
    """

    def __init__(self) -> None:
        """Inicializa el caso de uso de validación."""
        # Sin estado: el parser recibe la ruta del archivo, así que se crea en execute()
        pass

    def execute(self, file_path: str) -> ValidationResult:
        """Ejecuta la validación de un archivo DBML.

        Combina dos revisiones (A4): la gramática completa de DBML, con pydbml, que da
        la línea y columna del primer error de sintaxis; y las comprobaciones propias,
        que informan todos los problemas de una vez y nombran la tabla por
        ``(schema, table)``.
        Si pydbml rechaza algo que las comprobaciones propias no detectan, también es un
        error: el resultado nunca es válido para un archivo que el parser oficial
            rechaza.

        Un catálogo JSON (``.json``, D5) se valida contra ``scavengr.catalog/v1``:
        ver :meth:`_validate_catalog`.

        Args:
            file_path (str): Ruta del archivo DBML o del catálogo JSON a validar.

        Returns:
            ValidationResult: Resultado de la validación.
        """
        logger.info(f"Validando archivo: {file_path}")
        if is_catalog_path(file_path):
            return self._validate_catalog(file_path)

        issues: list[ValidationIssue] = []

        # Validación 1: Existencia del archivo
        if not os.path.exists(file_path):
            issue = ValidationIssue(
                severity="error", message=f"Archivo no encontrado: {file_path}"
            )
            logger.debug(issue.message)
            return ValidationResult(is_valid=False, file_path=file_path, issues=[issue])

        # Validación 2: Lectura del archivo
        try:
            content = input_limits.read_dbml(file_path, encoding="utf-8-sig")
        except InputTooLarge as e:
            issue = ValidationIssue(severity="error", message=str(e))
            logger.debug(issue.message)
            return ValidationResult(is_valid=False, file_path=file_path, issues=[issue])
        except (OSError, UnicodeDecodeError) as e:
            issue = ValidationIssue(
                severity="error", message=f"Error al leer archivo: {str(e)}"
            )
            logger.debug(issue.message)
            return ValidationResult(is_valid=False, file_path=file_path, issues=[issue])

        # Validación 3: gramática de DBML (pydbml)
        from scavengr.infrastructure.parsers.dbml_syntax import check_dbml

        check = check_dbml(content)
        if check and check.syntax:
            issues.append(
                ValidationIssue(
                    severity="error",
                    message=f"Sintaxis DBML inválida: {check.message}",
                    line=check.line,
                    column=check.column,
                )
            )

        # Validación 4: lectura con el parser propio
        try:
            from scavengr.infrastructure.parsers import DBMLParser

            parsed = DBMLParser(file_path).parse()
            schema = DatabaseSchema(
                name=parsed.get("name", "unknown"),
                tables=parsed.get("tables", []),
                relationships=parsed.get("relationships", []),
                indexes=parsed.get("indexes", []),
                metadata=parsed.get("metadata", {}),
            )
            table_names: list[str] = parsed.get(
                "table_names", [t.name for t in schema.tables]
            )
        except ValueError as e:
            issues.append(
                ValidationIssue(
                    severity="error",
                    message=f"Error al parsear DBML: {str(e)}",
                    context=str(e),
                )
            )
            logger.debug(issues[-1].message)
            return ValidationResult(is_valid=False, file_path=file_path, issues=issues)

        # Validación 5: estructura e integridad de relaciones (todas, no solo la
        # primera)
        own_errors = self._validate_schema_structure(schema, table_names)
        own_errors += self._validate_relationships(schema)
        issues.extend(own_errors)

        # Red de seguridad: lo que pydbml rechaza y las comprobaciones propias no vieron
        if (
            check
            and not check.syntax
            and not any(i.severity == "error" for i in own_errors)
        ):
            issues.append(
                ValidationIssue(
                    severity="error",
                    message=f"El parser de DBML rechaza el archivo: {check.message}",
                )
            )

        is_valid = not any(issue.severity == "error" for issue in issues)
        tables_count = len(schema.tables)
        relationships_count = len(schema.relationships)

        if is_valid:
            logger.info(
                f"Validación exitosa: "
                f"{tables_count} tablas, "
                f"{relationships_count} relaciones"
            )
            if issues:
                logger.debug(f"{len(issues)} advertencias encontradas")
        else:
            error_count = sum(1 for i in issues if i.severity == "error")
            logger.debug(f"Validación fallida: {error_count} errores")

        return ValidationResult(
            is_valid=is_valid,
            file_path=file_path,
            schema=schema,
            issues=issues,
            tables_count=tables_count,
            relationships_count=relationships_count,
        )

    def _validate_catalog(self, file_path: str) -> ValidationResult:
        """Valida un catálogo JSON contra ``scavengr.catalog/v1``.

        Errores: el archivo no existe, pesa más que el límite o no cumple el
        contrato. Avisos, como con un DBML: esquema vacío y tablas sin PK (una vista
        no tiene); y los avisos del catálogo que afectan al diccionario y al informe.
        Una tabla sin columnas o una FK a una tabla de fuera no son errores: el
        catálogo los admite y los avisa.
        """
        try:
            catalog = read_catalog_file(file_path)
        except ScavengrError as e:
            issue = ValidationIssue(severity="error", message=str(e))
            logger.debug(issue.message)
            return ValidationResult(is_valid=False, file_path=file_path, issues=[issue])

        schema = to_database_schema(catalog)
        issues = []
        if not schema.tables:
            issues.append(
                ValidationIssue(
                    severity="warning", message="No se encontraron tablas en el esquema"
                )
            )
        for table in schema.tables:
            if table.columns and not table.is_view:
                if not any(column.is_pk for column in table.columns):
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            message=f"Tabla '{table.name}' no tiene primary key "
                            "definida",
                        )
                    )
        issues.extend(
            ValidationIssue(severity="warning", message=message)
            for message in output_warnings(catalog)
        )
        logger.info(
            f"Catálogo válido: {len(schema.tables)} tablas, "
            f"{len(schema.relationships)} relaciones"
        )
        return ValidationResult(
            is_valid=True,
            file_path=file_path,
            schema=schema,
            issues=issues,
            tables_count=len(schema.tables),
            relationships_count=len(schema.relationships),
        )

    def _validate_schema_structure(
        self, schema: DatabaseSchema, table_names: list[str] | None = None
    ) -> list[ValidationIssue]:
        """Valida la estructura del esquema.

        Errores, porque el parser oficial de DBML los rechaza: tablas repetidas, tablas
        sin columnas, columnas repetidas, índices sin columnas o con una columna que la
        tabla no tiene. Avisos: esquema vacío y tablas sin PK, que son DBML válido.

        Args:
            schema (DatabaseSchema): Esquema a validar.
            table_names: Nombres de tabla en orden, con repetidos (el parser guarda
                solo la última de cada nombre en ``schema.tables``).

        Returns:
            List[ValidationIssue]: Lista de problemas encontrados.
        """
        issues = []

        # Validar que hay tablas
        if not schema.tables:
            issues.append(
                ValidationIssue(
                    severity="warning", message="No se encontraron tablas en el esquema"
                )
            )

        seen: dict[str, int] = {}
        for name in (
            table_names if table_names is not None else [t.name for t in schema.tables]
        ):
            qualified = _qualified(name)
            seen[qualified] = seen.get(qualified, 0) + 1
            if seen[qualified] == 2:
                issues.append(
                    ValidationIssue(
                        severity="error", message=f"Tabla '{qualified}' duplicada"
                    )
                )

        # Validar cada tabla
        for table in schema.tables:
            # Validar que la tabla tiene nombre
            if not table.name:
                issues.append(
                    ValidationIssue(
                        severity="error", message="Tabla sin nombre encontrada"
                    )
                )
                continue
            table_name = _qualified(table.name)

            # Validar que la tabla tiene columnas
            if not table.columns:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message=f"Tabla '{table_name}' sin columnas: DBML no la admite",
                    )
                )
                continue

            # Validar cada columna
            names_seen = set()
            for column in table.columns:
                # Validar nombre de columna
                if not column.name:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            message=f"Columna sin nombre en tabla '{table_name}'",
                        )
                    )
                elif column.name in names_seen:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            message=f"Columna '{column.name}' duplicada en la tabla "
                            f"'{table_name}'",
                        )
                    )
                names_seen.add(column.name)

                # Validar tipo de columna
                if not column.type:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            message=f"Columna '{column.name}' sin tipo en tabla "
                            f"'{table_name}'",
                        )
                    )

            issues.extend(self._validate_indexes(table, table_name, names_seen))

            # Validar que hay al menos una primary key (una vista no tiene, M2)
            has_pk = any(col.is_pk for col in table.columns)
            if not has_pk and not table.is_view:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        message=f"Tabla '{table_name}' no tiene primary key definida",
                    )
                )

        return issues

    @staticmethod
    def _validate_indexes(
        table: Table, table_name: str, column_names: set[str]
    ) -> list[ValidationIssue]:
        """Índices sin columnas o con columnas que la tabla no tiene (las expresiones no
        se revisan)."""
        issues = []
        for index in table.indexes:
            label = f"'{index.name}'" if index.name else "sin nombre"
            if not index.columns:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message=(
                            f"Índice sin columnas en la tabla '{table_name}' "
                            f"({label}): "
                            "DBML no lo admite"
                        ),
                    )
                )
                continue
            for column, is_expression in zip(
                index.columns, index.expressions, strict=True
            ):
                if not is_expression and column not in column_names:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            message=(
                                f"El índice {label} de la tabla '{table_name}' usa la "
                                f"columna '{column}', que la tabla no tiene"
                            ),
                        )
                    )
        return issues

    def _validate_relationships(self, schema: DatabaseSchema) -> list[ValidationIssue]:
        """Valida la integridad de las relaciones.

        Cada tabla se busca por ``(schema, table)``; un nombre sin esquema es de
        ``public``, como en DBML. Nunca se resuelve solo por el nombre de la tabla.

        Args:
            schema (DatabaseSchema): Esquema a validar.

        Returns:
            List[ValidationIssue]: Lista de problemas encontrados.
        """
        issues = []

        tables_dict = {_qualified(table.name): table for table in schema.tables}

        # Validar cada relación
        for relationship in schema.relationships:
            from_name = _qualified(relationship.from_table)
            to_name = _qualified(relationship.to_table)

            # Validar tabla origen
            if from_name not in tables_dict:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message="Relación referencia tabla origen inexistente: "
                        f"'{from_name}'",
                    )
                )
                continue

            # Validar tabla destino
            if to_name not in tables_dict:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message="Relación referencia tabla destino inexistente: "
                        f"'{to_name}'",
                    )
                )
                continue

            # Una columna que se referencia a sí misma: DBML no lo admite
            if (
                from_name == to_name
                and relationship.columns == relationship.ref_columns
            ):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message=(
                            f"La relación de '{from_name}."
                            f"{', '.join(relationship.columns)}' apunta a la misma "
                            "columna"
                        ),
                    )
                )
                continue

            # Validar cada columna de la FK (todas, si es compuesta)
            from_names = {col.name for col in tables_dict[from_name].columns}
            to_names = {col.name for col in tables_dict[to_name].columns}
            for from_column, to_column in relationship.column_pairs():
                if from_column not in from_names:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            message=(
                                f"Relación referencia columna origen inexistente: "
                                f"'{from_name}.{from_column}'"
                            ),
                        )
                    )
                if to_column not in to_names:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            message=(
                                f"Relación referencia columna destino inexistente: "
                                f"'{to_name}.{to_column}'"
                            ),
                        )
                    )

        return issues
