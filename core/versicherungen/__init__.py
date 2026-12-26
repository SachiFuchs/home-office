"""Multi-provider insurance document metadata package (data/versicherungen/)."""

from __future__ import annotations

from core.versicherungen.insurance_classifier import InsuranceClassifier
from core.versicherungen.insurance_query import InsuranceQuery
from core.versicherungen.insurance_scanner import InsuranceScanner
from core.versicherungen.insurance_stats import InsuranceStats
from core.versicherungen.insurance_store import InsuranceStore
from core.versicherungen.insurance_validator import InsuranceValidator
from core.versicherungen.universa_rules import UniversaRules
from core.versicherungen.universa_settlement_parser import UniversaSettlementParser
from core.versicherungen.universa_table_reader import UniversaTableReader

__all__ = [
    "InsuranceClassifier",
    "InsuranceQuery",
    "InsuranceScanner",
    "InsuranceStats",
    "InsuranceStore",
    "InsuranceValidator",
    "UniversaRules",
    "UniversaSettlementParser",
    "UniversaTableReader",
]
