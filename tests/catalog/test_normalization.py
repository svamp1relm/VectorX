"""Normalizer tests (stage 2, step 5): gaps and duplicates get machine
statuses instead of silent filling; normalization is deterministic and
re-running it on the same input is idempotent."""

from datetime import date
from decimal import Decimal

from vectorx.catalog.errors import (
    CONTRADICTORY_VALUES,
    DUPLICATE_VALUE,
    FIELD_REQUIRED,
    INCOMPARABLE_FLOWS,
)
from vectorx.catalog.models import DataStatus
from vectorx.catalog.normalization import (
    FieldValueInput,
    canonical_json,
    content_hash,
    normalize_field_values,
)


def _deposit_values() -> tuple[FieldValueInput, ...]:
    ref = "deposit_terms:BankA/Product"
    return (
        FieldValueInput("deposit_terms", ref, "FLD-001", value_text="RUB"),
        FieldValueInput(
            "deposit_terms", ref, "FLD-011", value_numeric=Decimal("0.15"), currency="RUB"
        ),
        FieldValueInput(
            "deposit_terms", ref, "FLD-012", value_numeric=Decimal(365)
        ),
    )


def test_missing_required_field_gets_machine_reason():
    values = (
        FieldValueInput("deposit_terms", "deposit_terms:BankA/Product", "FLD-001", value_text="RUB"),
    )
    result = normalize_field_values(values)
    missing = [v for v in result if v.status == DataStatus.PARTIAL]
    codes = {v.field_code for v in missing}
    assert {"FLD-011", "FLD-012"} <= codes
    assert all(v.status_reason == FIELD_REQUIRED for v in missing)
    assert all(v.value_numeric is None for v in missing)


def test_duplicate_values_are_flagged_not_deduplicated():
    values = _deposit_values() + (
        FieldValueInput(
            "deposit_terms",
            "deposit_terms:BankA/Product",
            "FLD-011",
            value_numeric=Decimal("0.15"),
            currency="RUB",
        ),
    )
    result = normalize_field_values(values)
    duplicates = [v for v in result if v.status_reason == DUPLICATE_VALUE]
    assert len(duplicates) == 1


def test_contradictory_values_are_quarantined():
    values = _deposit_values() + (
        FieldValueInput(
            "deposit_terms",
            "deposit_terms:BankA/Product",
            "FLD-011",
            value_numeric=Decimal("0.16"),
            currency="RUB",
        ),
    )
    result = normalize_field_values(values)
    contradictions = [
        v for v in result if v.status_reason == CONTRADICTORY_VALUES
    ]
    assert len(contradictions) == 2
    assert all(v.status == DataStatus.QUARANTINED for v in contradictions)


def test_mixed_currencies_in_one_entity_rejected():
    values = _deposit_values() + (
        FieldValueInput(
            "deposit_terms",
            "deposit_terms:BankA/Product",
            "FLD-015",
            value_numeric=Decimal(100),
            currency="USD",
        ),
    )
    result = normalize_field_values(values)
    mixed = [v for v in result if v.status_reason == INCOMPARABLE_FLOWS]
    assert mixed
    assert all(v.status == DataStatus.QUARANTINED for v in mixed)


def test_dated_schedule_entries_are_not_duplicates():
    ref = "ofz_terms:RU000A100000"
    values = tuple(
        FieldValueInput(
            "ofz_terms",
            ref,
            "FLD-025",
            value_numeric=Decimal(50),
            value_date=date(2026, month, 1),
            currency="RUB",
        )
        for month in (1, 7)
    )
    result = normalize_field_values(values)
    assert all(v.status == DataStatus.OK for v in result if v.field_code == "FLD-025")


def test_normalization_is_deterministic_and_idempotent():
    first = normalize_field_values(_deposit_values())
    second = normalize_field_values(_deposit_values())
    assert first == second
    serialized = [
        (v.entity_kind, v.entity_ref, v.field_code, v.value_numeric, v.status.value)
        for v in first
    ]
    assert canonical_json(serialized) == canonical_json(serialized)


def test_content_hash_is_stable():
    payload = {"b": [1, 2], "a": {"x": "0.15"}}
    assert content_hash(payload) == content_hash({"a": {"x": "0.15"}, "b": [1, 2]})
    assert content_hash(payload) != content_hash({"a": {"x": "0.16"}, "b": [1, 2]})
