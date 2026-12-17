"""Catalog service + PostgreSQL repository integration tests (stage 2,
steps 2–8) on an ephemeral cluster: provenance, idempotency, versioning,
deterministic reads, quality statuses and owner isolation."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from vectorx.catalog.errors import CatalogError, CatalogNotFoundError
from vectorx.catalog.models import DataStatus, PublicationStatus
from vectorx.catalog.service import CatalogService
from vectorx.storage.postgres.catalog_repository import PostgresCatalogRepository

GOLDEN_DIR = Path(__file__).parent / "golden"

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def service(clean_postgres_engine) -> CatalogService:
    return CatalogService(PostgresCatalogRepository(clean_postgres_engine), now=lambda: NOW)


def _import_user_snapshot(service: CatalogService, owner_id=None):
    content = (GOLDEN_DIR / "user_snapshot.input.json").read_text(encoding="utf-8")
    return service.import_snapshot("SRC-010", content, owner_id=owner_id)


def _official_deposit(**overrides):
    terms = {
        "bank": "Bank A",
        "product": "Срочный вклад",
        "variant_code": "bank-a-standard-181",
        "currency": "RUB",
        "min_amount": "10000",
        "max_amount": "1000000",
        "annual_rate": "0.18",
        "year_basis": 365,
        "term_days": 181,
        "accrual_method": "simple",
        "payout_date_rule": "maturity_date",
        "fees": {"opening": "0", "service": "0", "confirmed": True},
        "availability_terms": {"payout": "maturity_date", "confirmed": True},
        "rounding": {"decimal_places": 2, "mode": "half_up"},
        "early_redemption_terms": {"interest": "lost", "confirmed": True},
        "valid_from": "2026-01-15",
        "valid_to": "2026-04-01",
    }
    terms.update(overrides)
    return {
        "document": {
            "url": "https://bank-a.example/deposit-181",
            "date": "2026-01-15",
            "version": "2026-01-15",
        },
        "deposit_terms": [terms],
    }


def _import_official(service: CatalogService, payload: dict):
    return service.import_snapshot("SRC-003", json.dumps(payload), owner_id=None)


def _current_terms(service: CatalogService):
    points = service.list_deposit_terms(owner_scope=None)
    return tuple(point.value for point in points if point.value is not None)


def test_import_user_snapshot_stores_terms_with_provenance(service):
    snapshot = _import_user_snapshot(service)
    assert snapshot.status == DataStatus.OK
    assert snapshot.content_hash

    points = service.list_deposit_terms(owner_scope=None)
    assert len(points) == 1
    point = points[0]
    assert point.status == DataStatus.OK
    assert point.value is not None
    assert point.value.annual_rate == Decimal("0.15")
    assert point.value.version == 1
    provenance = point.provenance
    assert provenance is not None
    assert provenance.source_code == "SRC-010"
    assert provenance.snapshot_version == snapshot.content_hash
    assert provenance.normalization_version == "1.1.0"


def test_reimport_is_idempotent_and_read_is_deterministic(service):
    first = _import_user_snapshot(service)
    second = _import_user_snapshot(service)
    assert first.id == second.id
    assert len(service.list_snapshots(owner_scope=None)) == 1
    read_first = service.list_deposit_terms(owner_scope=None)
    read_second = service.list_deposit_terms(owner_scope=None)
    assert read_first == read_second


def test_correction_creates_new_version_without_rewriting(service, clean_postgres_engine):
    from sqlalchemy import text

    _import_user_snapshot(service)
    corrected = json.loads((GOLDEN_DIR / "user_snapshot.input.json").read_text(encoding="utf-8"))
    corrected["document"]["version"] = "2026.02"
    corrected["document"]["date"] = "2026-02-01"
    corrected["deposit_terms"][0]["annual_rate"] = "0.16"
    corrected["deposit_terms"][0]["valid_from"] = "2026-02-01"
    service.import_snapshot("SRC-010", json.dumps(corrected), owner_id=None)

    points = service.list_deposit_terms(owner_scope=None)
    assert len(points) == 1
    current = points[0].value
    assert current is not None
    assert current.version == 2
    assert current.annual_rate == Decimal("0.16")

    with clean_postgres_engine.begin() as conn:
        rows = conn.execute(
            text("SELECT version, annual_rate, valid_from, valid_to FROM deposit_terms ORDER BY version")
        ).all()
    assert len(rows) == 2
    old, new = rows
    assert old.version == 1 and str(old.valid_to) == "2026-02-01"
    assert new.version == 2 and str(new.valid_to) == "2027-01-15"


def test_quarantined_snapshot_is_not_served_as_current(service):
    payload = {
        "deposit_terms": [
            {
                "bank": "Bank Q",
                "product": "Implausible",
                "currency": "RUB",
                "annual_rate": "5",
                "year_basis": 365,
                "valid_from": "2026-01-15",
            }
        ]
    }
    snapshot = service.import_snapshot("SRC-010", json.dumps(payload), owner_id=None)
    assert snapshot.status == DataStatus.QUARANTINED
    points = service.list_deposit_terms(owner_scope=None)
    assert len(points) == 1
    assert points[0].status == DataStatus.QUARANTINED
    assert points[0].value is None
    assert points[0].reason


def test_manual_quarantine_hides_values(service):
    snapshot = _import_user_snapshot(service)
    service.quarantine_snapshot(snapshot.id, "manual review")
    points = service.list_deposit_terms(owner_scope=None)
    assert points[0].status == DataStatus.QUARANTINED
    assert points[0].value is None


def test_expired_terms_are_stale_for_later_calculation_date(service):
    _import_user_snapshot(service)
    points = service.list_deposit_terms(owner_scope=None, on_date=date(2027, 2, 1))
    assert points[0].status == DataStatus.STALE
    assert points[0].value is None


def test_missing_rate_is_partial_with_machine_reason(service):
    payload = {
        "deposit_terms": [
            {
                "bank": "Bank P",
                "product": "Unknown rate",
                "currency": "RUB",
                "year_basis": 365,
                "valid_from": "2026-01-15",
            }
        ]
    }
    service.import_snapshot("SRC-010", json.dumps(payload), owner_id=None)
    points = service.list_deposit_terms(owner_scope=None)
    assert points[0].status == DataStatus.PARTIAL
    assert points[0].reason and points[0].reason.startswith("FIELD_REQUIRED")
    assert points[0].value is not None
    assert points[0].value.annual_rate is None


def test_owner_isolation(service, clean_postgres_engine):
    from sqlalchemy import text

    with clean_postgres_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, role, is_active, created_at) "
                "VALUES (101, 'a@example.com', 'x', 'user', true, now()), "
                "(202, 'b@example.com', 'x', 'user', true, now())"
            )
        )
    _import_user_snapshot(service, owner_id=101)
    assert service.list_deposit_terms(owner_scope=101)
    assert service.list_deposit_terms(owner_scope=202) == ()
    with pytest.raises(CatalogNotFoundError):
        service.get_snapshot(1, owner_scope=202)


def test_key_rate_series_versioned_snapshot(service):
    content = (GOLDEN_DIR / "cbr_key_rate.input.json").read_text(encoding="utf-8")
    service.import_snapshot("SRC-007", content, owner_id=None)
    series = service.get_key_rate_series()
    assert [str(point.rate) for point in series] == ["0.16", "0.18", "0.20"]
    from vectorx.catalog.adapters.cbr_key_rate import key_rate_on

    assert key_rate_on(series, date(2024, 6, 1)).rate.to_eng_string() == "0.16"
    assert key_rate_on(series, date(2025, 1, 1)).rate.to_eng_string() == "0.18"
    assert key_rate_on(series, date(2023, 1, 1)) is None


def test_cbr_metal_prices_are_reference_quotes(service):
    content = (GOLDEN_DIR / "cbr_metals.input.json").read_text(encoding="utf-8")
    service.import_snapshot("SRC-004", content, owner_id=None)
    points = service.list_quotes(owner_scope=None, price_kind="reference")
    assert len(points) == 3
    assert all(p.value is not None and p.value.price_kind.value == "reference" for p in points)
    # reference prices never appear as provider ask/bid
    assert service.list_metal_terms(owner_scope=None) == ()


def test_tax_rule_versions_select_by_calculation_date(service):
    snapshot = _import_user_snapshot(service)
    service.insert_tax_rule(
        kind="deposit_ndfl",
        jurisdiction="RU",
        rule_version="ndfl-2024",
        valid_from=date(2024, 1, 1),
        valid_to=date(2025, 1, 1),
        payload={"rate": "0.13"},
        snapshot_id=snapshot.id,
    )
    service.insert_tax_rule(
        kind="deposit_ndfl",
        jurisdiction="RU",
        rule_version="ndfl-2025",
        valid_from=date(2025, 1, 1),
        valid_to=None,
        payload={"rate": "0.13", "threshold": "changed"},
        snapshot_id=snapshot.id,
    )
    assert service.get_tax_rule("deposit_ndfl", "RU", date(2024, 6, 1)).rule_version == "ndfl-2024"
    assert service.get_tax_rule("deposit_ndfl", "RU", date(2025, 6, 1)).rule_version == "ndfl-2025"
    assert service.get_tax_rule("deposit_ndfl", "RU", date(2023, 6, 1)) is None


def test_tariff_rule_versions(service):
    snapshot = _import_user_snapshot(service)
    service.insert_tariff_rule(
        subject_kind="broker_fee",
        subject_ref="Broker A",
        rule_version="v1",
        valid_from=date(2025, 1, 1),
        valid_to=date(2025, 7, 1),
        payload={"fee": "0.003"},
        snapshot_id=snapshot.id,
    )
    assert (
        service.get_tariff_rule("broker_fee", "Broker A", date(2025, 3, 1)).rule_version == "v1"
    )
    assert service.get_tariff_rule("broker_fee", "Broker A", date(2025, 8, 1)) is None


def test_invalid_rule_range_rejected(service):
    snapshot = _import_user_snapshot(service)
    with pytest.raises(CatalogError):
        service.insert_tax_rule(
            kind="k",
            jurisdiction="RU",
            rule_version="bad",
            valid_from=date(2025, 1, 1),
            valid_to=date(2024, 1, 1),
            payload={},
            snapshot_id=snapshot.id,
        )


def test_calendar_from_confirmed_snapshot(service):
    payload = {
        "calendar_days": [
            {"calendar_id": "RU", "date": "2026-01-01", "kind": "holiday"},
            {"calendar_id": "RU", "date": "2026-01-02", "kind": "workday"},
            {"calendar_id": "RU", "date": "2026-01-03", "kind": "weekend"},
        ]
    }
    service.import_snapshot("SRC-010", json.dumps(payload), owner_id=None)
    assert service.is_business_day("RU", date(2026, 1, 2)) is True
    assert service.is_business_day("RU", date(2026, 1, 1)) is False
    # unknown day → None, no implicit shifting
    assert service.is_business_day("RU", date(2026, 2, 1)) is None


def test_ofz_terms_and_events(service):
    _import_user_snapshot(service)
    points = service.list_ofz_terms()
    assert len(points) == 1
    terms = points[0].value
    assert terms is not None
    assert [str(c.amount) for c in terms.coupon_schedule] == ["31.78", "31.78"]

    payload = {
        "ofz_events": [
            {
                "isin": "RU000A100000",
                "kind": "offer",
                "date": "2027-01-21",
                "payload": {"note": "issuer offer"},
            }
        ]
    }
    service.import_snapshot("SRC-010", json.dumps(payload), owner_id=None)
    events = service.list_ofz_events("RU000A100000")
    assert len(events) == 1
    assert events[0].kind.value == "offer"


def test_unknown_source_rejected(service):
    with pytest.raises(CatalogError):
        service.import_snapshot("SRC-999", "{}", owner_id=None)


def test_source_without_adapter_rejected(service):
    """SRC-002 (MOEX) is a registered gap — import is refused."""
    with pytest.raises(CatalogError) as excinfo:
        service.import_snapshot("SRC-002", "{}", owner_id=None)
    assert excinfo.value.reason == "SOURCE_NOT_ADMITTED"


def test_stale_by_freshness_threshold(service, clean_postgres_engine):
    """A source admission with a freshness threshold marks old snapshots stale."""
    from sqlalchemy import text

    _import_user_snapshot(service)
    with clean_postgres_engine.begin() as conn:
        conn.execute(
            text("UPDATE data_sources SET admission = :a WHERE code = 'SRC-010'"),
            {"a": json.dumps({"freshness_days": 1})},
        )
    later_service = CatalogService(
        PostgresCatalogRepository(clean_postgres_engine),
        now=lambda: NOW + timedelta(days=10),
    )
    points = later_service.list_deposit_terms(owner_scope=None)
    assert points[0].status == DataStatus.STALE
    assert points[0].value is None


def test_operator_publication_is_visible_to_two_participants(service):
    snapshot = _import_official(service, _official_deposit())
    assert snapshot.status == DataStatus.OK
    terms = _current_terms(service)
    assert len(terms) == 1

    publication = service.publish_deposit_terms(terms[0].id, operator_id=None)
    assert publication.status == PublicationStatus.ACTIVE
    repeat = service.publish_deposit_terms(terms[0].id, operator_id=None)
    assert repeat.id == publication.id
    assert repeat.published_at == publication.published_at

    for owner_id in (1, 2):
        points = service.list_pilot_deposit_terms(
            owner_scope=owner_id, on_date=date(2026, 1, 20)
        )
        assert len(points) == 1
        assert points[0].value is not None
        assert points[0].value.variant_code == "bank-a-standard-181"


def test_private_participant_terms_stay_private(service, clean_postgres_engine):
    from sqlalchemy import text

    with clean_postgres_engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, email, password_hash, role, is_active, created_at) "
                          "VALUES (2, 'participant@example.com', 'x', 'user', true, :now)"),
                     {"now": NOW})

    public_snapshot = _import_official(service, _official_deposit())
    assert public_snapshot.status == DataStatus.OK
    public_terms = _current_terms(service)[0]
    service.publish_deposit_terms(public_terms.id, operator_id=None)

    private_payload = {
        "document": {"date": "2026-01-16", "version": "personal"},
        "deposit_terms": [
            {
                "bank": "My Bank",
                "product": "Продление",
                "variant_code": "my-bank-renewal",
                "currency": "RUB",
                "min_amount": "10000",
                "max_amount": "1000000",
                "annual_rate": "0.17",
                "year_basis": 365,
                "term_days": 181,
                "accrual_method": "simple",
                "payout_date_rule": "maturity_date",
                "fees": {"opening": "0", "service": "0", "confirmed": True},
                "availability_terms": {"payout": "maturity_date", "confirmed": True},
                "rounding": {"decimal_places": 2, "mode": "half_up"},
                "early_redemption_terms": {"interest": "lost", "confirmed": True},
                "valid_from": "2026-01-16",
            }
        ],
    }
    service.import_snapshot("SRC-010", json.dumps(private_payload), owner_id=2)
    private_terms = next(term for term in _current_terms(service) if term.owner_id == 2)

    with pytest.raises(CatalogError) as excinfo:
        service.publish_deposit_terms(private_terms.id, operator_id=None)
    assert excinfo.value.reason == "PERSONAL_SOURCE_NOT_PUBLISHABLE"

    own = service.list_pilot_deposit_terms(owner_scope=2, on_date=date(2026, 1, 20))
    other = service.list_pilot_deposit_terms(owner_scope=1, on_date=date(2026, 1, 20))
    assert len(own) == 2
    assert len(other) == 1
    assert {point.value.owner_id for point in own if point.value} == {None, 2}


def test_publication_requires_complete_pilot_terms(service):
    payload = _official_deposit(variant_code=None)
    payload["deposit_terms"][0].pop("term_days")
    _import_official(service, payload)
    terms = _current_terms(service)[0]

    with pytest.raises(CatalogError) as excinfo:
        service.publish_deposit_terms(terms.id, operator_id=None)
    assert excinfo.value.reason == "FIELD_REQUIRED"
    assert "variant_code" in excinfo.value.detail
    assert "term_days" in excinfo.value.detail


def test_same_product_variants_and_future_version_do_not_hide_active_offer(service):
    payload = _official_deposit()
    payload["deposit_terms"].append(
        _official_deposit(
            variant_code="bank-a-premium-365",
            annual_rate="0.20",
            term_days=365,
        )["deposit_terms"][0]
    )
    _import_official(service, payload)
    variants = _current_terms(service)
    assert len(variants) == 2
    assert {term.variant_code for term in variants} == {
        "bank-a-standard-181",
        "bank-a-premium-365",
    }
    for term in variants:
        service.publish_deposit_terms(term.id, operator_id=None)

    future = _official_deposit(
        annual_rate="0.19",
        valid_from="2026-02-01",
        valid_to="2026-05-01",
    )
    future["document"]["version"] = "2026-02-01"
    future["document"]["date"] = "2026-02-01"
    _import_official(service, future)
    all_terms = [
        term
        for term in service.list_deposit_terms(owner_scope=None)
        if term.value is not None
    ]
    future_terms = next(term.value for term in all_terms if term.value.version == 2)
    service.publish_deposit_terms(future_terms.id, operator_id=None)

    before = service.list_pilot_deposit_terms(owner_scope=1, on_date=date(2026, 1, 20))
    after = service.list_pilot_deposit_terms(owner_scope=1, on_date=date(2026, 2, 2))
    standard_before = [point.value for point in before if point.value.variant_code == "bank-a-standard-181"]
    standard_after = [point.value for point in after if point.value.variant_code == "bank-a-standard-181"]
    assert len(standard_before) == 1
    assert standard_before[0].annual_rate == Decimal("0.18")
    assert len(standard_after) == 1
    assert standard_after[0].annual_rate == Decimal("0.19")
    assert standard_after[0].version == 2
    assert standard_after[0].supersedes_id == standard_before[0].id


def test_stale_quarantined_and_unpublished_offers_have_clear_status(service, clean_postgres_engine):
    from sqlalchemy import text

    _import_official(service, _official_deposit())
    terms = _current_terms(service)[0]
    service.publish_deposit_terms(terms.id, operator_id=None)

    with clean_postgres_engine.begin() as conn:
        conn.execute(
            text("UPDATE data_sources SET admission = :a WHERE code = 'SRC-003'"),
            {"a": json.dumps({"freshness_days": 1})},
        )
        conn.execute(
            text("UPDATE snapshots SET received_at = received_at - interval '2 days'")
        )
    stale = service.list_pilot_deposit_terms(owner_scope=1, on_date=date(2026, 1, 20))
    assert stale[0].status == DataStatus.STALE
    assert stale[0].value is None
    assert stale[0].reason == "STALE"

    service.quarantine_snapshot(terms.snapshot_id, "manual review")
    quarantined = service.list_pilot_deposit_terms(owner_scope=1, on_date=date(2026, 1, 20))
    assert quarantined[0].status == DataStatus.QUARANTINED
    assert quarantined[0].reason == "manual review"

    retired = service.unpublish_deposit_terms(
        terms.id, operator_id=None, reason="operator rollback"
    )
    assert retired.status == PublicationStatus.RETIRED
    assert service.list_pilot_deposit_terms(owner_scope=1, on_date=date(2026, 1, 20)) == ()


def test_demo_snapshot_is_not_publishable_as_general_bank_terms(service):
    payload = _official_deposit()
    payload["demo"] = True
    snapshot = _import_official(service, payload)
    terms = _current_terms(service)[0]

    with pytest.raises(CatalogError) as excinfo:
        service.publish_deposit_terms(terms.id, operator_id=None)
    assert excinfo.value.reason == "DEMO_NOT_PUBLISHABLE"
    assert snapshot.payload["demo"] is True

    publication = service.publish_deposit_terms(
        terms.id, operator_id=None, allow_demo=True
    )
    assert publication.status == PublicationStatus.ACTIVE


def test_parallel_import_and_publication_do_not_duplicate(service):
    from concurrent.futures import ThreadPoolExecutor

    content = json.dumps(_official_deposit())
    with ThreadPoolExecutor(max_workers=2) as pool:
        snapshots = list(
            pool.map(lambda _: service.import_snapshot("SRC-003", content, owner_id=None), range(2))
        )
    assert snapshots[0].id == snapshots[1].id
    assert len(service.list_snapshots(owner_scope=None)) == 1

    terms = _current_terms(service)[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        publications = list(
            pool.map(lambda _: service.publish_deposit_terms(terms.id, operator_id=None), range(2))
        )
    assert publications[0].id == publications[1].id
    assert len(service.list_deposit_publications()) == 1
