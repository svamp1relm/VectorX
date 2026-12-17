"""Storage protocol of the catalog contour (stage 2).

The domain depends on this protocol only; the PostgreSQL implementation
lives in `vectorx.storage.postgres.catalog_repository` (library-first,
`docs/stage-1/01-architecture.md` rule 2). Scoped reads follow the stage-1
convention: `owner_scope=None` is unscoped (CLI / auth-disabled mode or
admin), otherwise only rows of exactly that owner are visible.
"""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Protocol

from vectorx.catalog.adapters.base import (
    AccountInput,
    CalendarDayInput,
    DepositTermsInput,
    MetalTermsInput,
    OfzEventInput,
    OfzTermsInput,
    QuoteInput,
)
from vectorx.catalog.models import (
    Account,
    CalendarDay,
    DataSource,
    DepositPublication,
    DepositTerms,
    FieldValue,
    Instrument,
    MetalTerms,
    OfzEvent,
    OfzTerms,
    Quote,
    Snapshot,
    SourceDocument,
    TariffRule,
    TaxRule,
)
from vectorx.catalog.normalization import FieldValueInput


class CatalogRepository(Protocol):
    def get_source_by_code(self, code: str) -> DataSource | None: ...

    def get_source(self, source_id: int) -> DataSource | None: ...

    def list_sources(self) -> tuple[DataSource, ...]: ...

    def upsert_document(
        self,
        *,
        source_id: int,
        owner_id: int | None,
        url: str | None,
        document_date: date | None,
        document_version: str | None,
        content_hash: str,
        description: str,
        now: datetime,
    ) -> SourceDocument: ...

    def find_snapshot(
        self, *, source_id: int, owner_id: int | None, content_hash: str
    ) -> Snapshot | None: ...

    def save_snapshot_bundle(
        self,
        *,
        source_id: int,
        document_id: int | None,
        owner_id: int | None,
        content_hash: str,
        as_of: datetime,
        received_at: datetime,
        status: str,
        status_reason: str,
        payload: dict,
        normalization_version: str,
        field_values: Sequence[FieldValueInput],
        deposit_terms: Sequence[DepositTermsInput],
        metal_terms: Sequence[MetalTermsInput],
        quotes: Sequence[QuoteInput],
        ofz_terms: Sequence[OfzTermsInput],
        ofz_events: Sequence[OfzEventInput],
        accounts: Sequence[AccountInput],
        calendar_days: Sequence[CalendarDayInput],
        now: datetime,
    ) -> Snapshot: ...

    def get_snapshot(self, snapshot_id: int, *, owner_scope: int | None) -> Snapshot | None: ...

    def list_snapshots(self, *, owner_scope: int | None) -> tuple[Snapshot, ...]: ...

    def latest_snapshot_by_source(self, source_code: str) -> Snapshot | None: ...

    def list_field_values(self, snapshot_id: int) -> tuple[FieldValue, ...]: ...

    def quarantine_snapshot(self, snapshot_id: int, reason: str) -> None: ...

    def list_current_deposit_terms(self, *, owner_scope: int | None) -> tuple[DepositTerms, ...]: ...

    def get_deposit_terms(
        self, deposit_terms_id: int, *, owner_scope: int | None
    ) -> DepositTerms | None: ...

    def list_pilot_deposit_terms(
        self, *, owner_scope: int | None, on_date: date | None
    ) -> tuple[DepositTerms, ...]: ...

    def publish_deposit_terms(
        self,
        *,
        deposit_terms_id: int,
        operator_id: int | None,
        now: datetime,
    ) -> DepositPublication: ...

    def unpublish_deposit_terms(
        self,
        *,
        deposit_terms_id: int,
        operator_id: int | None,
        now: datetime,
        reason: str,
    ) -> DepositPublication: ...

    def get_deposit_publication(
        self, publication_id: int
    ) -> DepositPublication | None: ...

    def list_deposit_publications(self) -> tuple[DepositPublication, ...]: ...

    def list_current_metal_terms(self, *, owner_scope: int | None) -> tuple[MetalTerms, ...]: ...

    def list_quotes(
        self, *, owner_scope: int | None, price_kind: str | None = None
    ) -> tuple[Quote, ...]: ...

    def list_current_ofz_terms(self) -> tuple[OfzTerms, ...]: ...

    def list_ofz_events(self, isin: str) -> tuple[OfzEvent, ...]: ...

    def list_accounts(self, *, owner_scope: int | None) -> tuple[Account, ...]: ...

    def get_instrument_by_isin(self, isin: str) -> Instrument | None: ...

    def list_calendar_days(self, calendar_id: str) -> tuple[CalendarDay, ...]: ...

    def insert_tax_rule(
        self,
        *,
        kind: str,
        jurisdiction: str,
        rule_version: str,
        valid_from: date,
        valid_to: date | None,
        payload: dict,
        snapshot_id: int,
        now: datetime,
    ) -> TaxRule: ...

    def list_tax_rules(
        self, *, kind: str | None = None, jurisdiction: str | None = None
    ) -> tuple[TaxRule, ...]: ...

    def insert_tariff_rule(
        self,
        *,
        subject_kind: str,
        subject_ref: str,
        rule_version: str,
        valid_from: date,
        valid_to: date | None,
        payload: dict,
        snapshot_id: int,
        now: datetime,
    ) -> TariffRule: ...

    def list_tariff_rules(
        self, *, subject_kind: str | None = None, subject_ref: str | None = None
    ) -> tuple[TariffRule, ...]: ...
