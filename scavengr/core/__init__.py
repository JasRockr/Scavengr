"""scavengr.core
=================

Capa de dominio - Lógica de negocio central.
Contiene entidades y servicios independientes de frameworks.

Módulos:
- entities: Entidades del dominio (Column, Table, Relationship, etc.)
- services: Servicios de dominio con lógica de negocio
- catalog_entities y embedded_catalog: el catálogo hacia el dominio y dentro del DBML
"""

from scavengr.core.entities import Column, DatabaseSchema, Index, Relationship, Table
from scavengr.core.services import (
    DescriptionGeneratorService,
    ExampleGeneratorService,
    MaskGeneratorService,
    ModuleClassifierService,
    ObservationGeneratorService,
    QualityCriteriaService,
    RegexInferenceService,
    RelationshipAnalyzer,
    SensitivityAnalyzerService,
    StatisticsAnalyzerService,
)

__all__ = [
    # Entities
    "Column",
    "Table",
    "Relationship",
    "Index",
    "DatabaseSchema",
    # Services
    "RegexInferenceService",
    "MaskGeneratorService",
    "QualityCriteriaService",
    "RelationshipAnalyzer",
    "ExampleGeneratorService",
    "ModuleClassifierService",
    "SensitivityAnalyzerService",
    "ObservationGeneratorService",
    "DescriptionGeneratorService",
    "StatisticsAnalyzerService",
]
