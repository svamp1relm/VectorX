"""Application service of the catalog contour (stage 2, steps 2–7).

Orchestrates adapters, normalization, provenance, versioning and the read
model. Read-model rule (step 6/8): a stale or quarantined snapshot is never
served as current — `DataPoint.value` is None and the machine reason is
returned instead.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, time

from vectorx.catalog.adapters import get_adapter, get_admission
from vectorx.catalog.adapters.base import Admission, KeyRatePoint
from vectorx.catalog.adapters.user_snapshot import (
    SOURCE_CODE as USER_SNAPSHOT_SOURCE_CODE,
)
from vectorx.catalog.adapters.user_snapshot import (
    validate_document_metadata,
)
from vectorx.catalog.errors import (
    DEMO_NOT_PUBLISHABLE,
    FIELD_REQUIRED,
    PERSONAL_SOURCE_NOT_PUBLISHABLE,
    SNAPSHOT_INVALID,
    SNAPSHOT_NOT_VERIFIED,
    SOURCE_NOT_ADMITTED,
    CatalogError,
    CatalogNotFoundError,
)
from vectorx.catalog.models import (
    Account,
    CalendarDay,
    CalendarDayKind,
    DataSource,
    DataStatus,
    DepositPublication,
    DepositTerms,
    FieldValue,
    MetalTerms,
    OfzEvent,
    OfzTerms,
    Provenance,
    Quote,
    Snapshot,
    TariffRule,
    TaxRule,
    utc_now,
)
from vectorx.catalog.normalization import (
    NORMALIZATION_VERSION,
    content_hash,
    normalize_field_values,
    parse_snapshot_payload,
)
from vectorx.catalog.quality import (
    DataPoint,
    check_annual_rate,
    check_ask_bid,
    check_price,
    freshness_status,
)
from vectorx.catalog.repository import CatalogRepository
from vectorx.catalog.rules import select_tariff_rule, select_tax_rule


class CatalogService:
    def __init__(
        self, repository: CatalogRepository, now: Callable[[], datetime] = utc_now
    ) -> None:
        self._repository = repository
        self._now = now

    # ---- write side -----------------------------------------------------

    def import_snapshot(
        self, source_code: str, content: str, *, owner_id: int | None, description: str = ""
    ) -> Snapshot:
        """Normalize and store one snapshot; re-importing identical content
        returns the existing snapshot (idempotency by content hash)."""
        source = self._repository.get_source_by_code(source_code)
        if source is None:
            raise CatalogError(SNAPSHOT_INVALID, f"unknown source {source_code!r}")
        admission = _admission_for(source.code, source.admission)
        if admission is None:
            raise CatalogError(
                SOURCE_NOT_ADMITTED,
                f"source {source_code} has no recorded admission (ADR-NEXT-08)",
            )
        adapter = get_adapter(source_code)
        if adapter is None:
            raise CatalogError(
                SOURCE_NOT_ADMITTED, f"source {source_code} has no admitted adapter"
            )

        payload = parse_snapshot_payload(content)
        validate_document_metadata(payload, source_code)
        output = adapter.normalize(payload)
        field_values = normalize_field_values(output.field_values)

        snapshot_hash = content_hash(payload)
        existing = self._repository.find_snapshot(
            source_id=source.id, owner_id=owner_id, content_hash=snapshot_hash
        )
        if existing is not None:
            return existing

        document_id = None
        document_meta = payload.get("document")
        if isinstance(document_meta, dict):
            document = self._repository.upsert_document(
                source_id=source.id,
                owner_id=owner_id,
                url=_optional_str(document_meta.get("url")),
                document_date=_optional_date(document_meta.get("date")),
                document_version=_optional_str(document_meta.get("version")),
                content_hash=content_hash(document_meta),
                description=description,
                now=self._now(),
            )
            document_id = document.id

        status, reason = _quarantine_verdict(output)
        return self._repository.save_snapshot_bundle(
            source_id=source.id,
            document_id=document_id,
            owner_id=owner_id,
            content_hash=snapshot_hash,
            as_of=_as_of(payload, self._now()),
            received_at=self._now(),
            status=status.value,
            status_reason=reason,
            payload=payload,
            normalization_version=NORMALIZATION_VERSION,
            field_values=field_values,
            deposit_terms=output.deposit_terms,
            metal_terms=output.metal_terms,
            quotes=output.quotes,
            ofz_terms=output.ofz_terms,
            ofz_events=output.ofz_events,
            accounts=output.accounts,
            calendar_days=output.calendar_days,
            now=self._now(),
        )

    def quarantine_snapshot(self, snapshot_id: int, reason: str) -> None:
        """Manual quarantine of a suspicious snapshot (admission rules)."""
        self._repository.quarantine_snapshot(snapshot_id, reason)

    def publish_deposit_terms(
        self,
        deposit_terms_id: int,
        *,
        operator_id: int | None,
        allow_demo: bool = False,
    ) -> DepositPublication:
        """Admit one complete common version for pilot participants.

        Import and publication remain separate actions. Personal SRC-010 input
        and demo snapshots cannot become general bank conditions through the
        normal operator path.
        """
        terms = self._repository.get_deposit_terms(deposit_terms_id, owner_scope=None)
        if terms is None:
            raise CatalogNotFoundError("deposit terms not found")
        snapshot = self._repository.get_snapshot(terms.snapshot_id, owner_scope=None)
        if snapshot is None:
            raise CatalogNotFoundError("deposit terms snapshot not found")
        source = self._repository.get_source(snapshot.source_id)
        if source is None:
            raise CatalogNotFoundError("deposit terms source not found")
        if source.code == USER_SNAPSHOT_SOURCE_CODE or terms.owner_id is not None:
            raise CatalogError(
                PERSONAL_SOURCE_NOT_PUBLISHABLE,
                "personal participant input cannot be published as common bank terms",
            )
        if snapshot.payload.get("demo") is True and not allow_demo:
            raise CatalogError(
                DEMO_NOT_PUBLISHABLE,
                "demo snapshots are isolated from the real pilot catalog",
            )
        if snapshot.status != DataStatus.OK:
            raise CatalogError(
                SNAPSHOT_NOT_VERIFIED,
                f"snapshot status is {snapshot.status.value}: {snapshot.status_reason}",
            )
        admission = _admission_for(source.code, source.admission)
        if admission is None:
            raise CatalogError(
                SOURCE_NOT_ADMITTED,
                f"source {source.code!r} has no recorded admission",
            )
        status, reason = freshness_status(snapshot, admission.freshness_days, self._now())
        if status != DataStatus.OK:
            raise CatalogError(reason or SNAPSHOT_NOT_VERIFIED, "snapshot is not current")
        self._validate_deposit_publication(terms)
        return self._repository.publish_deposit_terms(
            deposit_terms_id=deposit_terms_id, operator_id=operator_id, now=self._now()
        )

    def unpublish_deposit_terms(
        self,
        deposit_terms_id: int,
        *,
        operator_id: int | None,
        reason: str = "",
    ) -> DepositPublication:
        terms = self._repository.get_deposit_terms(deposit_terms_id, owner_scope=None)
        if terms is None:
            raise CatalogNotFoundError("deposit terms not found")
        return self._repository.unpublish_deposit_terms(
            deposit_terms_id=deposit_terms_id,
            operator_id=operator_id,
            now=self._now(),
            reason=reason,
        )

    def get_deposit_publication(self, publication_id: int) -> DepositPublication:
        publication = self._repository.get_deposit_publication(publication_id)
        if publication is None:
            raise CatalogNotFoundError("deposit publication not found")
        return publication

    def list_deposit_publications(self) -> tuple[DepositPublication, ...]:
        return self._repository.list_deposit_publications()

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
    ) -> TaxRule:
        """A regime change is a new versioned row; old rules stay untouched."""
        if valid_to is not None and valid_to <= valid_from:
            raise CatalogError(FIELD_REQUIRED, "valid_to must be after valid_from")
        return self._repository.insert_tax_rule(
            kind=kind,
            jurisdiction=jurisdiction,
            rule_version=rule_version,
            valid_from=valid_from,
            valid_to=valid_to,
            payload=payload,
            snapshot_id=snapshot_id,
            now=self._now(),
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
    ) -> TariffRule:
        if valid_to is not None and valid_to <= valid_from:
            raise CatalogError(FIELD_REQUIRED, "valid_to must be after valid_from")
        return self._repository.insert_tariff_rule(
            subject_kind=subject_kind,
            subject_ref=subject_ref,
            rule_version=rule_version,
            valid_from=valid_from,
            valid_to=valid_to,
            payload=payload,
            snapshot_id=snapshot_id,
            now=self._now(),
        )

    # ---- read model ------------------------------------------------------

    def get_snapshot(self, snapshot_id: int, *, owner_scope: int | None) -> Snapshot:
        snapshot = self._repository.get_snapshot(snapshot_id, owner_scope=owner_scope)
        if snapshot is None:
            raise CatalogNotFoundError(f"snapshot {snapshot_id} not found")
        return snapshot

    def list_sources(self) -> tuple[DataSource, ...]:
        return self._repository.list_sources()

    def list_field_values(
        self, snapshot_id: int, *, owner_scope: int | None
    ) -> tuple[FieldValue, ...]:
        self.get_snapshot(snapshot_id, owner_scope=owner_scope)
        return self._repository.list_field_values(snapshot_id)

    def list_snapshots(self, *, owner_scope: int | None) -> tuple[Snapshot, ...]:
        return self._repository.list_snapshots(owner_scope=owner_scope)

    def list_deposit_terms(
        self, *, owner_scope: int | None, on_date: date | None = None
    ) -> tuple[DataPoint[DepositTerms], ...]:
        return tuple(
            self._point(
                terms,
                terms.snapshot_id,
                owner_scope,
                on_date,
                valid_to=terms.valid_to,
                missing=("annual_rate",) if terms.annual_rate is None else (),
            )
            for terms in self._repository.list_current_deposit_terms(owner_scope=owner_scope)
        )

    def list_pilot_deposit_terms(
        self, *, owner_scope: int | None, on_date: date | None = None
    ) -> tuple[DataPoint[DepositTerms], ...]:
        """Published common offers plus the participant's private offers.

        The repository has already applied visibility. Snapshot provenance is
        therefore read unscoped here; this does not expose private values
        because their term rows never enter this result for another owner.
        """
        return tuple(
            self._point(
                terms,
                terms.snapshot_id,
                None,
                on_date,
                valid_to=terms.valid_to,
                missing=_pilot_missing_fields(terms),
            )
            for terms in self._repository.list_pilot_deposit_terms(
                owner_scope=owner_scope, on_date=on_date
            )
        )

    def list_metal_terms(
        self, *, owner_scope: int | None, on_date: date | None = None
    ) -> tuple[DataPoint[MetalTerms], ...]:
        return tuple(
            self._point(
                terms,
                terms.snapshot_id,
                owner_scope,
                on_date,
                valid_to=terms.valid_to,
                missing=tuple(
                    name
                    for name, value in (("ask", terms.ask), ("bid", terms.bid))
                    if value is None
                ),
            )
            for terms in self._repository.list_current_metal_terms(owner_scope=owner_scope)
        )

    def list_quotes(
        self, *, owner_scope: int | None, price_kind: str | None = None
    ) -> tuple[DataPoint[Quote], ...]:
        return tuple(
            self._point(quote, quote.snapshot_id, owner_scope, None, valid_to=None, missing=())
            for quote in self._repository.list_quotes(owner_scope=owner_scope, price_kind=price_kind)
        )

    def list_ofz_terms(self, *, on_date: date | None = None) -> tuple[DataPoint[OfzTerms], ...]:
        return tuple(
            self._point(
                terms,
                terms.snapshot_id,
                None,
                on_date,
                valid_to=terms.valid_to,
                missing=("redemption_amount",) if terms.redemption_amount is None else (),
            )
            for terms in self._repository.list_current_ofz_terms()
        )

    def list_accounts(self, *, owner_scope: int | None) -> tuple[Account, ...]:
        return self._repository.list_accounts(owner_scope=owner_scope)

    def list_ofz_events(self, isin: str) -> tuple[OfzEvent, ...]:
        return self._repository.list_ofz_events(isin)

    def get_key_rate_series(self) -> tuple[KeyRatePoint, ...]:
        """The versioned key rate series from the latest ok SRC-007 snapshot."""
        snapshot = self._repository.latest_snapshot_by_source("SRC-007")
        if snapshot is None or snapshot.status != DataStatus.OK:
            return ()
        from vectorx.catalog.adapters.cbr_key_rate import CbrKeyRateAdapter

        return CbrKeyRateAdapter().normalize(snapshot.payload).key_rate_series

    def get_calendar(self, calendar_id: str) -> tuple[CalendarDay, ...]:
        """Effective calendar: per day the entry of the latest ok snapshot."""
        days = self._repository.list_calendar_days(calendar_id)
        ok_snapshots = {
            snapshot.id
            for snapshot in self._repository.list_snapshots(owner_scope=None)
            if snapshot.status == DataStatus.OK
        }
        effective: dict[date, CalendarDay] = {}
        for day in days:
            if day.snapshot_id not in ok_snapshots:
                continue
            current = effective.get(day.day)
            if current is None or day.snapshot_id > current.snapshot_id:
                effective[day.day] = day
        return tuple(effective[d] for d in sorted(effective))

    def is_business_day(self, calendar_id: str, day: date) -> bool | None:
        """None when the day is unknown — no implicit shifting to the next
        workday without an instrument rule (`02-glossary.md` §2)."""
        kinds = {entry.day: entry.kind for entry in self.get_calendar(calendar_id)}
        kind = kinds.get(day)
        if kind is None:
            return None
        return kind == CalendarDayKind.WORKDAY

    def get_tax_rule(self, kind: str, jurisdiction: str, on_date: date) -> TaxRule | None:
        """The rule effective on the calculation date; None means the tax
        context is unknown and the net result must be null (`TAX_UNKNOWN`)."""
        return select_tax_rule(
            self._repository.list_tax_rules(kind=kind, jurisdiction=jurisdiction),
            kind,
            jurisdiction,
            on_date,
        )

    def get_tariff_rule(
        self, subject_kind: str, subject_ref: str, on_date: date
    ) -> TariffRule | None:
        return select_tariff_rule(
            self._repository.list_tariff_rules(subject_kind=subject_kind, subject_ref=subject_ref),
            subject_kind,
            subject_ref,
            on_date,
        )

    # ---- internals --------------------------------------------------------

    def _point(
        self,
        value,
        snapshot_id: int,
        owner_scope: int | None,
        on_date: date | None,
        *,
        valid_to: date | None,
        missing: tuple[str, ...],
    ) -> DataPoint:
        snapshot = self._repository.get_snapshot(snapshot_id, owner_scope=owner_scope)
        if snapshot is None:
            return DataPoint(None, DataStatus.QUARANTINED, "snapshot not visible", None)
        source = self._repository.get_source(snapshot.source_id)
        admission = _admission_for(source.code, source.admission) if source else None
        status, reason = freshness_status(
            snapshot, admission.freshness_days if admission else None, self._now()
        )
        if (
            status == DataStatus.OK
            and on_date is not None
            and valid_to is not None
            and valid_to < on_date
        ):
            status, reason = DataStatus.STALE, "VALID_RANGE_EXPIRED"
        provenance = Provenance(
            source_code=source.code if source else "unknown",
            as_of=snapshot.as_of,
            received_at=snapshot.received_at,
            snapshot_version=snapshot.content_hash,
            normalization_version=snapshot.normalization_version,
        )
        if status != DataStatus.OK:
            return DataPoint(None, status, reason, provenance)
        if missing:
            return DataPoint(
                value, DataStatus.PARTIAL, f"{FIELD_REQUIRED}: {', '.join(missing)}", provenance
            )
        return DataPoint(value, DataStatus.OK, "", provenance)

    def _validate_deposit_publication(self, terms: DepositTerms) -> None:
        missing = _pilot_missing_fields(terms)
        if missing:
            raise CatalogError(
                FIELD_REQUIRED, f"publication requires {', '.join(missing)}"
            )
        if terms.currency != "RUB":
            raise CatalogError(
                FIELD_REQUIRED, "pilot publication requires currency RUB"
            )
        assert terms.min_amount is not None
        assert terms.max_amount is not None
        assert terms.annual_rate is not None
        assert terms.term_days is not None
        if terms.min_amount <= 0 or terms.max_amount < terms.min_amount:
            raise CatalogError(SNAPSHOT_INVALID, "invalid deposit amount bounds")
        if terms.annual_rate <= 0:
            raise CatalogError(SNAPSHOT_INVALID, "annual_rate must be positive")
        if terms.valid_to is not None and terms.valid_to < terms.valid_from:
            raise CatalogError(SNAPSHOT_INVALID, "valid_to is before valid_from")
        if terms.accrual_method not in ("simple", "monthly_capitalization"):
            raise CatalogError(
                SNAPSHOT_INVALID, f"unsupported accrual_method {terms.accrual_method!r}"
            )
        if terms.accrual_method == "monthly_capitalization":
            capitalization = terms.capitalization or {}
            if capitalization.get("frequency") != "monthly":
                raise CatalogError(
                    SNAPSHOT_INVALID, "monthly capitalization requires a monthly schedule"
                )
            if capitalization.get("calendar_rule") != "calendar_month":
                raise CatalogError(
                    SNAPSHOT_INVALID,
                    "monthly capitalization requires an explicit calendar rule",
                )
            if capitalization.get("month_end_rule") != "clamp_to_month_end":
                raise CatalogError(
                    SNAPSHOT_INVALID,
                    "monthly capitalization requires an explicit month-end rule",
                )
            if capitalization.get("last_partial_period") != "actual_days":
                raise CatalogError(
                    SNAPSHOT_INVALID,
                    "monthly capitalization requires an explicit last-period rule",
                )
        rounding = terms.rounding or {}
        if rounding.get("mode") != "half_up" or not isinstance(
            rounding.get("decimal_places"), int
        ):
            raise CatalogError(
                SNAPSHOT_INVALID, "publication requires an explicit rounding rule"
            )
        if terms.payout_date_rule not in ("maturity_date", "next_business_day"):
            raise CatalogError(
                SNAPSHOT_INVALID,
                f"unsupported payout_date_rule {terms.payout_date_rule!r}",
            )
        for name, payload in (
            ("fees", terms.fees),
            ("availability_terms", terms.availability_terms),
            ("early_redemption_terms", terms.early_redemption_terms),
        ):
            if not payload or payload.get("confirmed") is not True:
                raise CatalogError(
                    FIELD_REQUIRED, f"publication requires confirmed {name}"
                )


def _pilot_missing_fields(terms: DepositTerms) -> tuple[str, ...]:
    return tuple(
        name
        for name, value in (
            ("variant_code", terms.variant_code),
            ("min_amount", terms.min_amount),
            ("max_amount", terms.max_amount),
            ("annual_rate", terms.annual_rate),
            ("year_basis", terms.year_basis),
            ("term_days", terms.term_days),
            ("accrual_method", terms.accrual_method),
            ("payout_date_rule", terms.payout_date_rule),
            ("fees", terms.fees),
            ("availability_terms", terms.availability_terms),
            ("early_redemption_terms", terms.early_redemption_terms),
        )
        if value is None
    )


def _admission_for(source_code: str, db_admission: dict | None) -> Admission | None:
    if db_admission:
        return Admission(
            source_code=source_code,
            rights=str(db_admission.get("rights", "")),
            rate_limits=str(db_admission.get("rate_limits", "")),
            retry_timeout=str(db_admission.get("retry_timeout", "")),
            response_schema=str(db_admission.get("response_schema", "")),
            freshness_days=db_admission.get("freshness_days"),
            quarantine_rules=tuple(db_admission.get("quarantine_rules", ())),
        )
    return get_admission(source_code)


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CatalogError(SNAPSHOT_INVALID, f"invalid document date {value!r}") from exc


def _as_of(payload: dict, now: datetime) -> datetime:
    raw = payload.get("as_of")
    if isinstance(raw, str):
        try:
            day = date.fromisoformat(raw)
        except ValueError as exc:
            raise CatalogError(SNAPSHOT_INVALID, f"invalid as_of {raw!r}") from exc
        return datetime.combine(day, time.min, tzinfo=UTC)
    return now


def _quarantine_verdict(output) -> tuple[DataStatus, str]:
    """Suspicious values (out of range, reversed ask/bid) quarantine the
    whole snapshot; quarantined values never reach the calculation contour."""
    for terms in output.deposit_terms:
        reason = check_annual_rate(terms.annual_rate)
        if reason:
            return DataStatus.QUARANTINED, reason
    for terms in output.metal_terms:
        reason = check_ask_bid(terms.ask, terms.bid)
        if reason:
            return DataStatus.QUARANTINED, reason
    for quote in output.quotes:
        reason = check_price(quote.price)
        if reason:
            return DataStatus.QUARANTINED, reason
    return DataStatus.OK, ""
