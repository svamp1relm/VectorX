"""Adapter contract tests (stage 2, steps 2–3, 8): each admitted adapter
normalizes its golden snapshot into byte-identical output; forbidden and
incomplete inputs are rejected with machine reasons."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from vectorx.catalog.adapters import get_adapter
from vectorx.catalog.adapters.base import AdapterOutput
from vectorx.catalog.adapters.user_snapshot import validate_document_metadata
from vectorx.catalog.errors import (
    ASK_BID_REVERSED,
    DOCUMENT_INCOMPLETE,
    FIELD_REQUIRED,
    SNAPSHOT_INVALID,
    VALUE_OUT_OF_RANGE,
    CatalogError,
)
from vectorx.catalog.normalization import canonical_json, parse_snapshot_payload

GOLDEN_DIR = Path(__file__).parent / "golden"


def _serialize(output: AdapterOutput) -> str:
    """Deterministic serialization of the normalized output for golden tests."""

    def default(value: object) -> str:
        if hasattr(value, "value"):
            return str(value.value)
        return str(value)

    return canonical_json(json.loads(json.dumps(asdict(output), default=default)))


@pytest.mark.parametrize(
    ("source_code", "fixture"),
    [
        ("SRC-010", "user_snapshot"),
        ("SRC-007", "cbr_key_rate"),
        ("SRC-004", "cbr_metals"),
        # SRC-001/003/005 are served by the user snapshot adapter as verified
        # manual input until their own admission (stage-2 plan, step 3).
        ("SRC-003", "user_snapshot"),
    ],
)
def test_adapter_normalizes_golden_snapshot_byte_identical(source_code: str, fixture: str):
    adapter = get_adapter(source_code)
    assert adapter is not None
    raw = (GOLDEN_DIR / f"{fixture}.input.json").read_text(encoding="utf-8")
    output = adapter.normalize(parse_snapshot_payload(raw))
    expected = (GOLDEN_DIR / f"{fixture}.expected.json").read_text(encoding="utf-8")
    assert _serialize(output) == expected.strip()


def test_golden_normalization_is_repeatable():
    adapter = get_adapter("SRC-010")
    raw = (GOLDEN_DIR / "user_snapshot.input.json").read_text(encoding="utf-8")
    first = _serialize(adapter.normalize(parse_snapshot_payload(raw)))
    second = _serialize(adapter.normalize(parse_snapshot_payload(raw)))
    assert first == second


def test_user_snapshot_rejects_reversed_ask_bid():
    adapter = get_adapter("SRC-010")
    payload = {
        "metal_terms": [
            {
                "provider": "P",
                "metal": "XAU",
                "unit": "gram",
                "asset_form": "oms",
                "ask": "100",
                "bid": "200",
                "currency": "RUB",
                "valid_from": "2026-01-15",
            }
        ]
    }
    with pytest.raises(CatalogError) as excinfo:
        adapter.normalize(payload)
    assert excinfo.value.reason == ASK_BID_REVERSED


def test_documented_sources_require_document_metadata():
    with pytest.raises(CatalogError) as excinfo:
        validate_document_metadata({}, "SRC-003")
    assert excinfo.value.reason == DOCUMENT_INCOMPLETE
    with pytest.raises(CatalogError):
        validate_document_metadata({"document": {"url": "https://x"}}, "SRC-005")
    validate_document_metadata(
        {"document": {"url": "https://x", "date": "2026-01-15", "version": "v1"}}, "SRC-001"
    )
    # SRC-010 itself does not require document metadata.
    validate_document_metadata({}, "SRC-010")


def test_key_rate_adapter_rejects_duplicate_dates():
    adapter = get_adapter("SRC-007")
    payload = {
        "series": [
            {"date": "2024-01-01", "rate": "0.16"},
            {"date": "2024-01-01", "rate": "0.17"},
        ]
    }
    with pytest.raises(CatalogError) as excinfo:
        adapter.normalize(payload)
    assert excinfo.value.reason == SNAPSHOT_INVALID


def test_key_rate_adapter_rejects_implausible_rate():
    adapter = get_adapter("SRC-007")
    with pytest.raises(CatalogError) as excinfo:
        adapter.normalize({"series": [{"date": "2024-01-01", "rate": "5"}]})
    assert excinfo.value.reason == VALUE_OUT_OF_RANGE


def test_key_rate_adapter_requires_series():
    adapter = get_adapter("SRC-007")
    with pytest.raises(CatalogError) as excinfo:
        adapter.normalize({})
    assert excinfo.value.reason == FIELD_REQUIRED


def test_cbr_metals_adapter_is_reference_only():
    adapter = get_adapter("SRC-004")
    output = adapter.normalize(
        {"series": [{"date": "2026-01-15", "metal": "XAU", "price": "8100.50"}]}
    )
    assert all(quote.price_kind.value == "reference" for quote in output.quotes)


def test_cbr_metals_adapter_rejects_unknown_metal():
    adapter = get_adapter("SRC-004")
    with pytest.raises(CatalogError) as excinfo:
        adapter.normalize({"series": [{"date": "2026-01-15", "metal": "XXX", "price": "1"}]})
    assert excinfo.value.reason == SNAPSHOT_INVALID


def test_moex_has_no_adapter():
    """SRC-002 stays a registered gap — no adapter until contractual rights
    are confirmed (`05-sources.md` section 5)."""
    assert get_adapter("SRC-002") is None
