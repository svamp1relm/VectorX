"""PostgreSQL persistence for the catalog contour (stage 2).

Implements `vectorx.catalog.repository.CatalogRepository`. One
`save_snapshot_bundle` call stores the snapshot, its field values and all
normalized entities in a single transaction; versioning closes the previous
version's effective range instead of rewriting history (`01-data-model.md`
section 4). Scoped reads follow the stage-1 `_owned` convention.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import Select, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vectorx.catalog.adapters.base import (
    AccountInput,
    CalendarDayInput,
    DepositTermsInput,
    MetalTermsInput,
    OfzEventInput,
    OfzTermsInput,
    QuoteInput,
)
from vectorx.catalog.errors import CatalogNotFoundError
from vectorx.catalog.models import (
    Account,
    Amortization,
    AssetForm,
    CalendarDay,
    CalendarDayKind,
    Coupon,
    DataSource,
    DataStatus,
    DepositPublication,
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
    PublicationStatus,
    Quote,
    Snapshot,
    SourceDocument,
    TariffRule,
    TaxRule,
)
from vectorx.catalog.normalization import FieldValueInput
from vectorx.storage.postgres.catalog_models import (
    AccountRow,
    BankRow,
    CalendarDayRow,
    DataSourceRow,
    DepositPublicationRow,
    DepositTermsRow,
    FieldValueRow,
    InstrumentRow,
    MetalTermsRow,
    OfzEventRow,
    OfzTermsRow,
    QuoteRow,
    SnapshotRow,
    SourceDocumentRow,
    TariffRuleRow,
    TaxRuleRow,
)


def _owned(row_owner_id: int | None, scope_owner_id: int | None) -> bool:
    return scope_owner_id is None or row_owner_id == scope_owner_id


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


class PostgresCatalogRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ---- sources and documents -------------------------------------------

    def get_source_by_code(self, code: str) -> DataSource | None:
        with Session(self._engine) as session:
            row = session.scalar(select(DataSourceRow).where(DataSourceRow.code == code))
            return _source_from_row(row) if row else None

    def get_source(self, source_id: int) -> DataSource | None:
        with Session(self._engine) as session:
            row = session.get(DataSourceRow, source_id)
            return _source_from_row(row) if row else None

    def list_sources(self) -> tuple[DataSource, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(select(DataSourceRow).order_by(DataSourceRow.code)).all()
            return tuple(_source_from_row(row) for row in rows)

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
    ) -> SourceDocument:
        with Session(self._engine) as session:
            row = session.scalar(
                select(SourceDocumentRow).where(
                    SourceDocumentRow.source_id == source_id,
                    SourceDocumentRow.content_hash == content_hash,
                    _owner_clause(SourceDocumentRow.owner_id, owner_id),
                )
            )
            if row is None:
                try:
                    row = SourceDocumentRow(
                        source_id=source_id,
                        owner_id=owner_id,
                        url=url,
                        document_date=document_date,
                        document_version=document_version,
                        content_hash=content_hash,
                        description=description,
                        created_at=now,
                    )
                    session.add(row)
                    session.flush()
                except IntegrityError:
                    # A parallel import can win the unique index; reuse its
                    # row instead of creating a duplicate document.
                    session.rollback()
                    row = session.scalar(
                        select(SourceDocumentRow).where(
                            SourceDocumentRow.source_id == source_id,
                            SourceDocumentRow.content_hash == content_hash,
                            _owner_clause(SourceDocumentRow.owner_id, owner_id),
                        )
                    )
                    if row is None:
                        raise
            session.commit()
            return _document_from_row(row)

    # ---- snapshots ---------------------------------------------------------

    def find_snapshot(
        self, *, source_id: int, owner_id: int | None, content_hash: str
    ) -> Snapshot | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(SnapshotRow).where(
                    SnapshotRow.source_id == source_id,
                    SnapshotRow.content_hash == content_hash,
                    _owner_clause(SnapshotRow.owner_id, owner_id),
                )
            )
            return _snapshot_from_row(row) if row else None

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
    ) -> Snapshot:
        with Session(self._engine) as session:
            snapshot = SnapshotRow(
                source_id=source_id,
                document_id=document_id,
                owner_id=owner_id,
                content_hash=content_hash,
                as_of=as_of,
                received_at=received_at,
                status=status,
                status_reason=status_reason,
                payload=payload,
                normalization_version=normalization_version,
                created_at=now,
            )
            session.add(snapshot)
            try:
                session.flush()
            except IntegrityError:
                # Same content may be imported concurrently. The unique hash
                # index wins; return its committed snapshot without a second
                # bundle or publication side effect.
                session.rollback()
                existing = session.scalar(
                    select(SnapshotRow).where(
                        SnapshotRow.source_id == source_id,
                        SnapshotRow.content_hash == content_hash,
                        _owner_clause(SnapshotRow.owner_id, owner_id),
                    )
                )
                if existing is None:
                    raise
                return _snapshot_from_row(existing)

            session.add_all(
                FieldValueRow(
                    snapshot_id=snapshot.id,
                    entity_kind=value.entity_kind,
                    entity_ref=value.entity_ref,
                    field_code=value.field_code,
                    value_numeric=value.value_numeric,
                    value_text=value.value_text,
                    value_date=value.value_date,
                    currency=value.currency,
                    status=value.status.value,
                    status_reason=value.status_reason,
                )
                for value in field_values
            )

            for terms in deposit_terms:
                bank = _get_or_create_bank(session, terms.bank_name, now)
                _versioned_insert(
                    session,
                    DepositTermsRow,
                    _current_version_query(
                        DepositTermsRow,
                        DepositTermsRow.bank_id == bank.id,
                        DepositTermsRow.product_name == terms.product_name,
                        DepositTermsRow.variant_code == terms.variant_code,
                        _owner_clause(DepositTermsRow.owner_id, owner_id),
                    ),
                    {
                        "bank_id": bank.id,
                        "product_name": terms.product_name,
                        "variant_code": terms.variant_code,
                        "owner_id": owner_id,
                        "currency": terms.currency,
                        "min_amount": terms.min_amount,
                        "max_amount": terms.max_amount,
                        "annual_rate": terms.annual_rate,
                        "year_basis": terms.year_basis,
                        "term_days": terms.term_days,
                        "accrual_method": terms.accrual_method,
                        "payout_date_rule": terms.payout_date_rule,
                        "capitalization": terms.capitalization,
                        "fees": terms.fees,
                        "availability_terms": terms.availability_terms,
                        "rounding": terms.rounding,
                        "early_redemption_terms": terms.early_redemption_terms,
                        "insurance_status": terms.insurance_status.value,
                        "valid_from": terms.valid_from,
                        "valid_to": terms.valid_to,
                        "snapshot_id": snapshot.id,
                        "created_at": now,
                    },
                )

            for terms in metal_terms:
                _versioned_insert(
                    session,
                    MetalTermsRow,
                    _current_version_query(
                        MetalTermsRow,
                        MetalTermsRow.provider_name == terms.provider_name,
                        MetalTermsRow.metal == terms.metal,
                        MetalTermsRow.unit == terms.unit,
                        _owner_clause(MetalTermsRow.owner_id, owner_id),
                    ),
                    {
                        "provider_name": terms.provider_name,
                        "owner_id": owner_id,
                        "metal": terms.metal,
                        "unit": terms.unit,
                        "asset_form": terms.asset_form.value,
                        "ask": terms.ask,
                        "bid": terms.bid,
                        "currency": terms.currency,
                        "valid_from": terms.valid_from,
                        "valid_to": terms.valid_to,
                        "snapshot_id": snapshot.id,
                        "created_at": now,
                    },
                )

            for quote in quotes:
                instrument_id = None
                if quote.instrument_isin:
                    instrument = session.scalar(
                        select(InstrumentRow).where(
                            InstrumentRow.isin == quote.instrument_isin
                        )
                    )
                    instrument_id = instrument.id if instrument else None
                session.add(
                    QuoteRow(
                        instrument_id=instrument_id,
                        metal=quote.metal,
                        unit=quote.unit,
                        price_kind=quote.price_kind.value,
                        price=quote.price,
                        currency=quote.currency,
                        as_of=_day_start(quote.as_of),
                        snapshot_id=snapshot.id,
                        owner_id=owner_id,
                        created_at=now,
                    )
                )

            for terms in ofz_terms:
                instrument = _get_or_create_instrument(
                    session, terms.isin, terms.name, terms.currency, now
                )
                _versioned_insert(
                    session,
                    OfzTermsRow,
                    _current_version_query(
                        OfzTermsRow, OfzTermsRow.instrument_id == instrument.id
                    ),
                    {
                        "instrument_id": instrument.id,
                        "face_value": terms.face_value,
                        "currency": terms.currency,
                        "issue_date": terms.issue_date,
                        "maturity_date": terms.maturity_date,
                        "redemption_amount": terms.redemption_amount,
                        "coupon_schedule": [
                            {"date": flow.day.isoformat(), "amount": str(flow.amount)}
                            for flow in terms.coupon_schedule
                        ],
                        "amortization_schedule": [
                            {"date": flow.day.isoformat(), "amount": str(flow.amount)}
                            for flow in terms.amortization_schedule
                        ],
                        "valid_from": terms.valid_from,
                        "valid_to": terms.valid_to,
                        "snapshot_id": snapshot.id,
                        "created_at": now,
                    },
                )

            for event in ofz_events:
                instrument = session.scalar(
                    select(InstrumentRow).where(InstrumentRow.isin == event.isin)
                )
                if instrument is None:
                    continue
                session.add(
                    OfzEventRow(
                        instrument_id=instrument.id,
                        kind=event.kind.value,
                        event_date=event.event_date,
                        payload=event.payload,
                        snapshot_id=snapshot.id,
                        created_at=now,
                    )
                )

            for account in accounts:
                existing = session.scalar(
                    select(AccountRow).where(
                        AccountRow.kind == account.kind,
                        AccountRow.name == account.name,
                        _owner_clause(AccountRow.owner_id, owner_id),
                    )
                )
                if existing is None:
                    session.add(
                        AccountRow(
                            owner_id=owner_id,
                            kind=account.kind,
                            name=account.name,
                            currency=account.currency,
                            created_at=now,
                        )
                    )

            session.add_all(
                CalendarDayRow(
                    calendar_id=day.calendar_id,
                    day=day.day,
                    kind=day.kind.value,
                    snapshot_id=snapshot.id,
                )
                for day in calendar_days
            )

            session.commit()
            return _snapshot_from_row(snapshot)

    def get_snapshot(self, snapshot_id: int, *, owner_scope: int | None) -> Snapshot | None:
        with Session(self._engine) as session:
            row = session.get(SnapshotRow, snapshot_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            return _snapshot_from_row(row)

    def list_snapshots(self, *, owner_scope: int | None) -> tuple[Snapshot, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                _scoped(select(SnapshotRow).order_by(SnapshotRow.id), SnapshotRow.owner_id, owner_scope)
            ).all()
            return tuple(_snapshot_from_row(row) for row in rows)

    def latest_snapshot_by_source(self, source_code: str) -> Snapshot | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(SnapshotRow)
                .join(DataSourceRow, SnapshotRow.source_id == DataSourceRow.id)
                .where(DataSourceRow.code == source_code)
                .order_by(SnapshotRow.id.desc())
                .limit(1)
            )
            return _snapshot_from_row(row) if row else None

    def list_field_values(self, snapshot_id: int) -> tuple[FieldValue, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(FieldValueRow)
                .where(FieldValueRow.snapshot_id == snapshot_id)
                .order_by(FieldValueRow.id)
            ).all()
            return tuple(_field_value_from_row(row) for row in rows)

    def quarantine_snapshot(self, snapshot_id: int, reason: str) -> None:
        with Session(self._engine) as session:
            row = session.get(SnapshotRow, snapshot_id)
            if row is not None:
                row.status = DataStatus.QUARANTINED.value
                row.status_reason = reason
            session.commit()

    # ---- entity reads --------------------------------------------------------

    def list_current_deposit_terms(self, *, owner_scope: int | None) -> tuple[DepositTerms, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                _scoped(
                    _current_only(select(DepositTermsRow), DepositTermsRow).order_by(DepositTermsRow.id),
                    DepositTermsRow.owner_id,
                    owner_scope,
                )
            ).all()
            return tuple(_deposit_from_row(row) for row in rows)

    def get_deposit_terms(
        self, deposit_terms_id: int, *, owner_scope: int | None
    ) -> DepositTerms | None:
        with Session(self._engine) as session:
            row = session.scalar(
                _scoped(
                    select(DepositTermsRow).where(DepositTermsRow.id == deposit_terms_id),
                    DepositTermsRow.owner_id,
                    owner_scope,
                )
            )
            return _deposit_from_row(row) if row else None

    def list_pilot_deposit_terms(
        self, *, owner_scope: int | None, on_date: date | None
    ) -> tuple[DepositTerms, ...]:
        """Published common terms plus the caller's private terms.

        `owner_scope=None` deliberately means “anonymous local demo”: only
        explicitly published common rows are returned, never all legacy rows.
        With a date, an effective historical version remains selectable even
        when a future version has already superseded it.
        """
        with Session(self._engine) as session:
            visible = or_(
                DepositPublicationRow.status == PublicationStatus.ACTIVE.value,
                DepositTermsRow.owner_id == owner_scope,
            )
            if owner_scope is None:
                visible = DepositPublicationRow.status == PublicationStatus.ACTIVE.value

            stmt = (
                select(DepositTermsRow)
                .join(
                    DepositPublicationRow,
                    DepositPublicationRow.deposit_terms_id == DepositTermsRow.id,
                    isouter=True,
                )
                .where(visible)
            )
            if on_date is None:
                stmt = _current_only(stmt, DepositTermsRow)
            else:
                stmt = stmt.where(
                    DepositTermsRow.valid_from <= on_date,
                    or_(
                        DepositTermsRow.valid_to.is_(None),
                        DepositTermsRow.valid_to >= on_date,
                    ),
                )
            rows = session.scalars(stmt.order_by(DepositTermsRow.id)).all()
            return tuple(_deposit_from_row(row) for row in rows)

    def publish_deposit_terms(
        self,
        *,
        deposit_terms_id: int,
        operator_id: int | None,
        now: datetime,
    ) -> DepositPublication:
        with Session(self._engine) as session:
            session.execute(
                postgresql_insert(DepositPublicationRow)
                .values(
                    deposit_terms_id=deposit_terms_id,
                    published_by=operator_id,
                    published_at=now,
                    status=PublicationStatus.ACTIVE.value,
                )
                .on_conflict_do_nothing(index_elements=[DepositPublicationRow.deposit_terms_id])
            )
            row = session.scalar(
                select(DepositPublicationRow).where(
                    DepositPublicationRow.deposit_terms_id == deposit_terms_id
                )
            )
            if row is None:
                raise CatalogNotFoundError("deposit publication was not created")
            if row.status == PublicationStatus.RETIRED.value:
                row.status = PublicationStatus.ACTIVE.value
                row.published_by = operator_id
                row.published_at = now
                row.retired_at = None
                row.retired_by = None
                row.reason = ""
            session.commit()
            return _publication_from_row(row)

    def unpublish_deposit_terms(
        self,
        *,
        deposit_terms_id: int,
        operator_id: int | None,
        now: datetime,
        reason: str,
    ) -> DepositPublication:
        with Session(self._engine) as session:
            row = session.scalar(
                select(DepositPublicationRow).where(
                    DepositPublicationRow.deposit_terms_id == deposit_terms_id
                )
            )
            if row is None:
                raise CatalogNotFoundError("deposit publication not found")
            if row.status == PublicationStatus.ACTIVE.value:
                row.status = PublicationStatus.RETIRED.value
                row.retired_at = now
                row.retired_by = operator_id
                row.reason = reason
            session.commit()
            return _publication_from_row(row)

    def get_deposit_publication(self, publication_id: int) -> DepositPublication | None:
        with Session(self._engine) as session:
            row = session.get(DepositPublicationRow, publication_id)
            return _publication_from_row(row) if row else None

    def list_deposit_publications(self) -> tuple[DepositPublication, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(DepositPublicationRow).order_by(DepositPublicationRow.id)
            ).all()
            return tuple(_publication_from_row(row) for row in rows)

    def list_current_metal_terms(self, *, owner_scope: int | None) -> tuple[MetalTerms, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                _scoped(
                    _current_only(select(MetalTermsRow), MetalTermsRow).order_by(MetalTermsRow.id),
                    MetalTermsRow.owner_id,
                    owner_scope,
                )
            ).all()
            return tuple(_metal_from_row(row) for row in rows)

    def list_quotes(
        self, *, owner_scope: int | None, price_kind: str | None = None
    ) -> tuple[Quote, ...]:
        with Session(self._engine) as session:
            stmt = select(QuoteRow).order_by(QuoteRow.as_of, QuoteRow.id)
            if price_kind is not None:
                stmt = stmt.where(QuoteRow.price_kind == price_kind)
            rows = session.scalars(
                _scoped(stmt, QuoteRow.owner_id, owner_scope)
            ).all()
            return tuple(_quote_from_row(row) for row in rows)

    def list_current_ofz_terms(self) -> tuple[OfzTerms, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                _current_only(select(OfzTermsRow), OfzTermsRow).order_by(OfzTermsRow.id)
            ).all()
            return tuple(_ofz_from_row(row) for row in rows)

    def list_ofz_events(self, isin: str) -> tuple[OfzEvent, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(OfzEventRow)
                .join(InstrumentRow, OfzEventRow.instrument_id == InstrumentRow.id)
                .where(InstrumentRow.isin == isin)
                .order_by(OfzEventRow.event_date, OfzEventRow.id)
            ).all()
            return tuple(
                OfzEvent(
                    id=row.id,
                    instrument_id=row.instrument_id,
                    kind=OfzEventKind(row.kind),
                    event_date=row.event_date,
                    payload=row.payload,
                    snapshot_id=row.snapshot_id,
                    created_at=row.created_at,
                )
                for row in rows
            )

    def list_accounts(self, *, owner_scope: int | None) -> tuple[Account, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                _scoped(select(AccountRow).order_by(AccountRow.id), AccountRow.owner_id, owner_scope)
            ).all()
            return tuple(
                Account(
                    id=row.id,
                    owner_id=row.owner_id,
                    kind=row.kind,
                    name=row.name,
                    currency=row.currency,
                    created_at=row.created_at,
                )
                for row in rows
            )

    def get_instrument_by_isin(self, isin: str) -> Instrument | None:
        with Session(self._engine) as session:
            row = session.scalar(select(InstrumentRow).where(InstrumentRow.isin == isin))
            return _instrument_from_row(row) if row else None

    def list_calendar_days(self, calendar_id: str) -> tuple[CalendarDay, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CalendarDayRow)
                .where(CalendarDayRow.calendar_id == calendar_id)
                .order_by(CalendarDayRow.day)
            ).all()
            return tuple(
                CalendarDay(
                    id=row.id,
                    calendar_id=row.calendar_id,
                    day=row.day,
                    kind=CalendarDayKind(row.kind),
                    snapshot_id=row.snapshot_id,
                )
                for row in rows
            )

    # ---- versioned rules ------------------------------------------------------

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
    ) -> TaxRule:
        with Session(self._engine) as session:
            row = TaxRuleRow(
                kind=kind,
                jurisdiction=jurisdiction,
                rule_version=rule_version,
                valid_from=valid_from,
                valid_to=valid_to,
                payload=payload,
                snapshot_id=snapshot_id,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return TaxRule(
                id=row.id,
                kind=row.kind,
                jurisdiction=row.jurisdiction,
                rule_version=row.rule_version,
                valid_from=row.valid_from,
                valid_to=row.valid_to,
                payload=row.payload,
                snapshot_id=row.snapshot_id,
                created_at=row.created_at,
            )

    def list_tax_rules(
        self, *, kind: str | None = None, jurisdiction: str | None = None
    ) -> tuple[TaxRule, ...]:
        with Session(self._engine) as session:
            stmt = select(TaxRuleRow).order_by(TaxRuleRow.id)
            if kind is not None:
                stmt = stmt.where(TaxRuleRow.kind == kind)
            if jurisdiction is not None:
                stmt = stmt.where(TaxRuleRow.jurisdiction == jurisdiction)
            return tuple(
                TaxRule(
                    id=row.id,
                    kind=row.kind,
                    jurisdiction=row.jurisdiction,
                    rule_version=row.rule_version,
                    valid_from=row.valid_from,
                    valid_to=row.valid_to,
                    payload=row.payload,
                    snapshot_id=row.snapshot_id,
                    created_at=row.created_at,
                )
                for row in session.scalars(stmt).all()
            )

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
    ) -> TariffRule:
        with Session(self._engine) as session:
            row = TariffRuleRow(
                subject_kind=subject_kind,
                subject_ref=subject_ref,
                rule_version=rule_version,
                valid_from=valid_from,
                valid_to=valid_to,
                payload=payload,
                snapshot_id=snapshot_id,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _tariff_from_row(row)

    def list_tariff_rules(
        self, *, subject_kind: str | None = None, subject_ref: str | None = None
    ) -> tuple[TariffRule, ...]:
        with Session(self._engine) as session:
            stmt = select(TariffRuleRow).order_by(TariffRuleRow.id)
            if subject_kind is not None:
                stmt = stmt.where(TariffRuleRow.subject_kind == subject_kind)
            if subject_ref is not None:
                stmt = stmt.where(TariffRuleRow.subject_ref == subject_ref)
            return tuple(_tariff_from_row(row) for row in session.scalars(stmt).all())


# ---- helpers -----------------------------------------------------------------


def _owner_clause(column, owner_id: int | None):
    """Exact-owner match for writes/lookups: NULL matches NULL (local mode)."""
    if owner_id is None:
        return column.is_(None)
    return column == owner_id


def _scoped(stmt: Select, column, owner_scope: int | None) -> Select:
    """Scoped reads: None = unscoped (CLI/auth-disabled/admin); otherwise only
    rows of exactly that owner — legacy NULL-owner rows stay invisible."""
    if owner_scope is None:
        return stmt
    return stmt.where(column == owner_scope)


def _current_version_query(model, *clauses) -> Select:
    """Latest version of a natural key = the row no other version supersedes."""
    return _current_only(select(model).where(*clauses), model)


def _current_only(stmt: Select, model) -> Select:
    return stmt.where(
        model.id.notin_(select(model.supersedes_id).where(model.supersedes_id.isnot(None)))
    )


def _versioned_insert(session: Session, model, current_query: Select, values: dict) -> None:
    """Insert a new version: supersede the current row and close its effective
    range at the new version's `valid_from`; history is never rewritten."""
    current = session.scalar(current_query)
    version = 1
    supersedes_id = None
    if current is not None:
        version = current.version + 1
        supersedes_id = current.id
        if current.valid_to is None or current.valid_to > values["valid_from"]:
            current.valid_to = values["valid_from"]
    session.add(model(version=version, supersedes_id=supersedes_id, **values))


def _get_or_create_bank(session: Session, name: str, now: datetime) -> BankRow:
    bank = session.scalar(select(BankRow).where(BankRow.name == name))
    if bank is None:
        bank = BankRow(name=name, created_at=now)
        session.add(bank)
        session.flush()
    return bank


def _get_or_create_instrument(
    session: Session, isin: str, name: str, currency: str, now: datetime
) -> InstrumentRow:
    instrument = session.scalar(select(InstrumentRow).where(InstrumentRow.isin == isin))
    if instrument is None:
        instrument = InstrumentRow(
            isin=isin,
            kind=InstrumentKind.OFZ.value,
            name=name,
            currency=currency,
            issuer="",
            created_at=now,
        )
        session.add(instrument)
        session.flush()
    return instrument


def _source_from_row(row: DataSourceRow) -> DataSource:
    return DataSource(
        id=row.id,
        code=row.code,
        name=row.name,
        admission=row.admission,
        created_at=row.created_at,
    )


def _document_from_row(row: SourceDocumentRow) -> SourceDocument:
    return SourceDocument(
        id=row.id,
        source_id=row.source_id,
        owner_id=row.owner_id,
        url=row.url,
        document_date=row.document_date,
        document_version=row.document_version,
        content_hash=row.content_hash,
        description=row.description,
        created_at=row.created_at,
    )


def _snapshot_from_row(row: SnapshotRow) -> Snapshot:
    return Snapshot(
        id=row.id,
        source_id=row.source_id,
        document_id=row.document_id,
        owner_id=row.owner_id,
        content_hash=row.content_hash,
        as_of=row.as_of,
        received_at=row.received_at,
        status=DataStatus(row.status),
        status_reason=row.status_reason,
        payload=row.payload,
        normalization_version=row.normalization_version,
        created_at=row.created_at,
    )


def _field_value_from_row(row: FieldValueRow) -> FieldValue:
    return FieldValue(
        id=row.id,
        snapshot_id=row.snapshot_id,
        entity_kind=row.entity_kind,
        entity_ref=row.entity_ref,
        field_code=row.field_code,
        value_numeric=row.value_numeric,
        value_text=row.value_text,
        value_date=row.value_date,
        currency=row.currency,
        status=DataStatus(row.status),
        status_reason=row.status_reason,
    )


def _deposit_from_row(row: DepositTermsRow) -> DepositTerms:
    return DepositTerms(
        id=row.id,
        bank_id=row.bank_id,
        bank_name=row.bank.name,
        product_name=row.product_name,
        variant_code=row.variant_code,
        owner_id=row.owner_id,
        currency=row.currency,
        min_amount=row.min_amount,
        max_amount=row.max_amount,
        annual_rate=row.annual_rate,
        year_basis=row.year_basis,
        term_days=row.term_days,
        accrual_method=row.accrual_method,
        payout_date_rule=row.payout_date_rule,
        capitalization=row.capitalization,
        fees=row.fees,
        availability_terms=row.availability_terms,
        rounding=row.rounding,
        early_redemption_terms=row.early_redemption_terms,
        insurance_status=InsuranceStatus(row.insurance_status),
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        snapshot_id=row.snapshot_id,
        version=row.version,
        supersedes_id=row.supersedes_id,
        created_at=row.created_at,
    )


def _publication_from_row(row: DepositPublicationRow) -> DepositPublication:
    return DepositPublication(
        id=row.id,
        deposit_terms_id=row.deposit_terms_id,
        published_by=row.published_by,
        published_at=row.published_at,
        retired_at=row.retired_at,
        retired_by=row.retired_by,
        status=PublicationStatus(row.status),
        reason=row.reason,
    )


def _metal_from_row(row: MetalTermsRow) -> MetalTerms:
    return MetalTerms(
        id=row.id,
        provider_name=row.provider_name,
        owner_id=row.owner_id,
        metal=row.metal,
        unit=row.unit,
        asset_form=AssetForm(row.asset_form),
        ask=row.ask,
        bid=row.bid,
        currency=row.currency,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        snapshot_id=row.snapshot_id,
        version=row.version,
        supersedes_id=row.supersedes_id,
        created_at=row.created_at,
    )


def _ofz_from_row(row: OfzTermsRow) -> OfzTerms:
    return OfzTerms(
        id=row.id,
        instrument_id=row.instrument_id,
        face_value=row.face_value,
        currency=row.currency,
        issue_date=row.issue_date,
        maturity_date=row.maturity_date,
        redemption_amount=row.redemption_amount,
        coupon_schedule=tuple(
            Coupon(date.fromisoformat(flow["date"]), Decimal(str(flow["amount"])))
            for flow in row.coupon_schedule
        ),
        amortization_schedule=tuple(
            Amortization(date.fromisoformat(flow["date"]), Decimal(str(flow["amount"])))
            for flow in row.amortization_schedule
        ),
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        snapshot_id=row.snapshot_id,
        version=row.version,
        supersedes_id=row.supersedes_id,
        created_at=row.created_at,
    )


def _quote_from_row(row: QuoteRow) -> Quote:
    return Quote(
        id=row.id,
        instrument_id=row.instrument_id,
        metal=row.metal,
        unit=row.unit,
        price_kind=PriceKind(row.price_kind),
        price=row.price,
        currency=row.currency,
        as_of=row.as_of,
        snapshot_id=row.snapshot_id,
        owner_id=row.owner_id,
        created_at=row.created_at,
    )


def _instrument_from_row(row: InstrumentRow) -> Instrument:
    return Instrument(
        id=row.id,
        isin=row.isin,
        kind=InstrumentKind(row.kind),
        name=row.name,
        currency=row.currency,
        issuer=row.issuer,
        created_at=row.created_at,
    )


def _tariff_from_row(row: TariffRuleRow) -> TariffRule:
    return TariffRule(
        id=row.id,
        subject_kind=row.subject_kind,
        subject_ref=row.subject_ref,
        rule_version=row.rule_version,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        payload=row.payload,
        snapshot_id=row.snapshot_id,
        created_at=row.created_at,
    )

