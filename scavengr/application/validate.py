"""Caso de uso para validación de archivos DBML.

Este módulo implementa la lógica de aplicación para validar la sintaxis
y estructura de archivos DBML.

Examples:
    >>> from scavengr.application.validate import ValidateDBML
    >>> use_case = ValidateDBML()
    >>> result = use_case.execute("schema.dbml")
    >>> print(result.is_valid)
    True

Author: Json Rivera
Date: 2025-09-26
Version: 0.0.1
"""

import logging
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from scavengr.core.entities import DatabaseSchema, Table

logger = logging.getLogger(__name__)


def _qualified(table_name: str) -> str:
    """``schema.tabla``; sin esquema, ``public``, como lo resuelve DBML."""
    return table_name if "." in table_name else f"public.{table_name}"


@dataclass
class ValidationIssue:
    """Representa un problema encontrado durante la validación.

    Attributes:
        severity (str): Nivel de severidad ('error', 'warning', 'info').
        line (Optional[int]): Número de línea donde ocurre el problema.
        column (Optional[int]): Columna dentro de esa línea, si se conoce.
        message (str): Descripción del problema.
        context (Optional[str]): Contexto adicional del problema.
    """

    severity: str
    message: str
    line: Optional[int] = None
    context: Optional[str] = None
    column: Optional[int] = None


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
    schema: Optional[DatabaseSchema] = None
    issues: List[ValidationIssue] = field(default_factory=list)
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

    def get_errors(self) -> List[ValidationIssue]:
        """Obtiene solo los errores.

        Returns:
            List[ValidationIssue]: Lista de errores.
        """
        return [issue for issue in self.issues if issue.severity == "error"]

    def get_warnings(self) -> List[ValidationIssue]:
        """Obtiene solo las advertencias.

        Returns:
            List[ValidationIssue]: Lista de advertencias.
        """
        return [issue for issue in self.issues if issue.severity == "warning"]


class ValidateDBML:
    """Caso de uso para validar archivos DBML.

    Realiza validación de:
    1. Existencia del archivo
    2. Sintaxis DBML correcta
    3. Estructura de tablas y columnas
    4. Referencias entre tablas
    5. Integridad de relaciones

    Examples:
        >>> use_case = ValidateDBML()
        >>> result = use_case.execute("schema.dbml")
        >>> if result.is_valid:
        ...     print(f"Válido: {result.tables_count} tablas")
        ... else:
        ...     for error in result.get_errors():
        ...         print(f"Error: {error.message}")
    """

    def __init__(self) -> None:
        """Inicializa el caso de uso de validación."""
        # Note: DBMLParser actual requiere file_path en constructor
        # No inicializamos el parser aquí
        pass

    def execute(self, file_path: str) -> ValidationResult:
        """Ejecuta la validación de un archivo DBML.

        Combina dos revisiones (A4): la gramática completa de DBML, con pydbml, que da la
        línea y columna del primer error de sintaxis; y las comprobaciones propias, que
        informan todos los problemas de una vez y nombran la tabla por ``(schema, table)``.
        Si pydbml rechaza algo que las comprobaciones propias no detectan, también es un
        error: el resultado nunca es válido para un archivo que el parser oficial rechaza.

        Args:
            file_path (str): Ruta del archivo DBML a validar.

        Returns:
            ValidationResult: Resultado de la validación.
        """
        logger.info(f"Validando archivo: {file_path}")

        issues: List[ValidationIssue] = []

        # Validación 1: Existencia del archivo
        if not os.path.exists(file_path):
            issue = ValidationIssue(
                severity="error", message=f"Archivo no encontrado: {file_path}"
            )
            logger.debug(issue.message)
            return ValidationResult(is_valid=False, file_path=file_path, issues=[issue])

        # Validación 2: Lectura del archivo
        try:
            with open(file_path, "r", encoding="utf-8-sig") as f:
                content = f.read()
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
            table_names: List[str] = parsed.get(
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

        # Validación 5: estructura e integridad de relaciones (todas, no solo la primera)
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

        # Validación 6: Validaciones de calidad (problemas de generación)
        issues.extend(self._validate_quality_issues(schema))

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

    def _validate_schema_structure(
        self, schema: DatabaseSchema, table_names: Optional[List[str]] = None
    ) -> List[ValidationIssue]:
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

        seen: Dict[str, int] = {}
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
                            message=f"Columna '{column.name}' duplicada en la tabla '{table_name}'",
                        )
                    )
                names_seen.add(column.name)

                # Validar tipo de columna
                if not column.type:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            message=f"Columna '{column.name}' sin tipo en tabla '{table_name}'",
                        )
                    )

            issues.extend(self._validate_indexes(table, table_name, names_seen))

            # Validar que hay al menos una primary key
            has_pk = any(col.is_pk for col in table.columns)
            if not has_pk:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        message=f"Tabla '{table_name}' no tiene primary key definida",
                    )
                )

        return issues

    @staticmethod
    def _validate_indexes(
        table: Table, table_name: str, column_names: Set[str]
    ) -> List[ValidationIssue]:
        """Índices sin columnas o con columnas que la tabla no tiene (las expresiones no se revisan)."""
        issues = []
        for index in table.indexes:
            label = f"'{index.name}'" if index.name else "sin nombre"
            if not index.columns:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message=(
                            f"Índice sin columnas en la tabla '{table_name}' ({label}): "
                            "DBML no lo admite"
                        ),
                    )
                )
                continue
            for column, is_expression in zip(index.columns, index.expressions):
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

    def _validate_relationships(self, schema: DatabaseSchema) -> List[ValidationIssue]:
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
                        message=f"Relación referencia tabla origen inexistente: '{from_name}'",
                    )
                )
                continue

            # Validar tabla destino
            if to_name not in tables_dict:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message=f"Relación referencia tabla destino inexistente: '{to_name}'",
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
                            f"{', '.join(relationship.columns)}' apunta a la misma columna"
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

    def _validate_quality_issues(self, schema: DatabaseSchema) -> List[ValidationIssue]:
        """Valida problemas de calidad de generación DBML.

        Detecta problemas que serán "arreglados" automáticamente durante la generación:
        1. PostgreSQL: Identificadores CamelCase sin escapar
        2. PostgreSQL: Tipos con espacios sin normalizar

        Args:
            schema (DatabaseSchema): Esquema a validar.

        Returns:
            List[ValidationIssue]: Lista de problemas de calidad detectados.
        """
        issues = []

        # Agrupar columnas por tabla para análisis más eficiente
        for table in schema.tables:
            # Detectar problemas PostgreSQL
            pgsql_issues = self._detect_postgresql_issues(table)
            issues.extend(pgsql_issues)

        return issues

    def _detect_postgresql_issues(self, table: Table) -> List[ValidationIssue]:
        """Detecta problemas de PostgreSQL.

        Args:
            table: Tabla a analizar.

        Returns:
            List[ValidationIssue]: Lista de problemas PostgreSQL.
        """
        issues: List[ValidationIssue] = []

        # Verificar si es tabla PostgreSQL
        if not self._is_postgresql_table(table):
            return issues

        for column in table.columns:
            col_name = column.name
            col_type = column.type or ""

            # Detectar CamelCase sin escapar
            if self._has_camelcase(col_name):
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        message=(
                            f"[PostgreSQL] Identificador CamelCase detectado '{col_name}' "
                            f"en tabla '{table.name}' sera escapado automaticamente "
                            'con comillas dobles ("ValidoDesde")'
                        ),
                        context=f"Columna: {col_name}",
                    )
                )

            # Detectar tipos con espacios
            if " " in col_type:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        message=(
                            f"[PostgreSQL] Tipo con espacios detectado '{col_type}' "
                            f"en columna '{col_name}' de tabla '{table.name}' "
                            "sera normalizado automaticamente (ej: 'timestamp without time zone' -> 'timestamp')"
                        ),
                        context=f"Columna: {col_name} | Tipo: {col_type}",
                    )
                )

        return issues

    def _is_postgresql_table(self, table: Table) -> bool:
        """Verifica si la tabla proviene de PostgreSQL.

        Args:
            table: Tabla a verificar.

        Returns:
            bool: True si es tabla PostgreSQL.
        """
        # Heurística: Verificar metadatos
        metadata = getattr(table, "metadata", {})
        engine = (
            metadata.get("engine", "").lower() if isinstance(metadata, dict) else ""
        )

        if "postgres" in engine or "postgresql" in engine or "pg" in engine:
            return True

        # Por convención: Si tiene tipos específicos de PostgreSQL
        for column in table.columns:
            col_type = (column.type or "").lower()
            pgsql_types = [
                "serial",
                "bigserial",
                "smallserial",
                "bytea",
                "timestamp without time zone",
                "timestamp with time zone",
                "character varying",
                "smallint",
                "uuid",
                "json",
                "jsonb",
            ]
            if any(pgsql_type in col_type for pgsql_type in pgsql_types):
                return True

        return False

    def _has_camelcase(self, identifier: str) -> bool:
        """Verifica si un identificador contiene CamelCase.

        Args:
            identifier (str): Identificador a verificar.

        Returns:
            bool: True si contiene CamelCase.
        """
        # CamelCase: Tiene mayúsculas internas (no al inicio de palabra)
        # Ejemplo: ValidoDesde, FechaModificacion, userID

        # Ignorar si es todo mayúsculas (CONSTANTE) o todo minúsculas
        if identifier.isupper() or identifier.islower():
            return False

        # Ignorar si es snake_case puro
        if "_" in identifier:
            # Verificar cada parte del snake_case
            parts = identifier.split("_")
            has_camelcase_part = False
            for part in parts:
                if (
                    part
                    and not part[0].isupper()
                    and any(c.isupper() for c in part[1:])
                ):
                    has_camelcase_part = True
                    break
            return has_camelcase_part

        # Si no tiene guión bajo y tiene mayúsculas internas, es CamelCase
        return any(c.isupper() for c in identifier[1:])
