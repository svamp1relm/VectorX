"""Data catalog contour (stage 2): normalized instrument/rule models,
source snapshots with provenance, deterministic normalization, data quality
and versioned tax/tariff rules. Library-first: no FastAPI/SQLAlchemy imports
outside `vectorx.storage`.
"""

from vectorx.catalog.errors import CatalogError
from vectorx.catalog.models import (
    Account,
    AssetForm,
    Bank,
    Broker,
    CalendarDay,
    CalendarDayKind,
    DataSource,
    DataStatus,
    DepositTerms,
    FieldValue,
    Instrument,
    InstrumentKind,
    InsuranceStatus,
    MetalTerms,
    OfzEvent,
    OfzEventKind,
    OfzTerms,
    PriceKind,
    Provenance,
    Quote,
    Snapshot,
    SourceDocument,
    TariffRule,
    TaxRule,
)
from vectorx.catalog.money import FxRate, Money
from vectorx.catalog.quality import DataPoint
from vectorx.catalog.service import CatalogService

__all__ = [
    "Account",
    "AssetForm",
    "Bank",
    "Broker",
    "CalendarDay",
    "CalendarDayKind",
    "CatalogError",
    "CatalogService",
    "DataPoint",
    "DataSource",
    "DataStatus",
    "DepositTerms",
    "FieldValue",
    "FxRate",
    "Instrument",
    "InstrumentKind",
    "InsuranceStatus",
    "MetalTerms",
    "Money",
    "OfzEvent",
    "OfzEventKind",
    "OfzTerms",
    "PriceKind",
    "Provenance",
    "Quote",
    "Snapshot",
    "SourceDocument",
    "TariffRule",
    "TaxRule",
]
