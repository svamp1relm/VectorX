"""Snapshot normalization (stage 2, steps 4–5).

Deterministic: the same raw snapshot always normalizes into the same field
values and entities, and re-normalizing the same content is idempotent
(uniqueness by `content_hash`). Gaps and duplicates get machine statuses —
there is no silent filling; corrections arrive as new snapshots and the old
ones are kept with provenance.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from vectorx.catalog.errors import (
    CONTRADICTORY_VALUES,
    DUPLICATE_VALUE,
    FIELD_REQUIRED,
    INCOMPARABLE_FLOWS,
    SNAPSHOT_INVALID,
    CatalogError,
)
from vectorx.catalog.models import DataStatus

NORMALIZATION_VERSION = "1.0.0"

# Required fields per entity kind: a missing value yields a `None` row with
# `FIELD_REQUIRED` instead of a substituted zero (`05-sources.md` section 3).
REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "deposit_terms": ("FLD-001", "FLD-011", "FLD-012"),
    "metal_terms": ("FLD-030", "FLD-031", "FLD-032", "FLD-033"),
    "ofz_terms": ("FLD-020", "FLD-022", "FLD-025", "FLD-027"),
    "quote": ("FLD-001", "FLD-007"),
}


def canonical_json(payload: Any) -> str:
    """Canonical serialization used for content hashing and golden tests."""
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )


def content_hash(payload: Any) -> str:
    """`snapshot_version`: SHA-256 of the canonical payload (glossary §2)."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class FieldValueInput:
    entity_kind: str
    entity_ref: str
    field_code: str
    value_numeric: Decimal | None = None
    value_text: str | None = None
    value_date: date | None = None
    currency: str | None = None
    status: DataStatus = DataStatus.OK
    status_reason: str = ""


# Fields that are legitimately multi-valued per entity (dated schedules):
# duplicates are judged per (field, date), not per field.
MULTI_VALUE_FIELDS = frozenset({"FLD-025", "FLD-026"})


def normalize_field_values(values: tuple[FieldValueInput, ...]) -> tuple[FieldValueInput, ...]:
    """Apply gap/duplicate/currency rules; output order is deterministic.

    - missing required field → appended row with all values None +
      `FIELD_REQUIRED`;
    - two conflicting values for the same field → both `CONTRADICTORY_VALUES`
      (quarantined at read time), identical repeats → `DUPLICATE_VALUE`;
    - monetary fields of one entity in different currencies →
      `INCOMPARABLE_FLOWS`.
    """
    by_key: dict[tuple, list[FieldValueInput]] = {}
    for value in values:
        key: tuple = (value.entity_kind, value.entity_ref, value.field_code)
        if value.field_code in MULTI_VALUE_FIELDS:
            key = (*key, value.value_date)
        by_key.setdefault(key, []).append(value)

    result: list[FieldValueInput] = []
    for key in sorted(by_key):
        group = by_key[key]
        distinct = {
            (v.value_numeric, v.value_text, v.value_date, v.currency) for v in group
        }
        if len(distinct) > 1:
            result.extend(
                _with_status(v, DataStatus.QUARANTINED, CONTRADICTORY_VALUES) for v in group
            )
        else:
            result.extend(
                _with_status(v, DataStatus.PARTIAL, DUPLICATE_VALUE) if i else v
                for i, v in enumerate(group)
            )

    currencies_by_entity: dict[tuple[str, str], set[str]] = {}
    for value in result:
        if value.currency:
            currencies_by_entity.setdefault((value.entity_kind, value.entity_ref), set()).add(
                value.currency
            )
    mixed = {ref for ref, currencies in currencies_by_entity.items() if len(currencies) > 1}
    if mixed:
        result = [
            _with_status(v, DataStatus.QUARANTINED, INCOMPARABLE_FLOWS)
            if (v.entity_kind, v.entity_ref) in mixed
            else v
            for v in result
        ]

    present = {(v.entity_kind, v.entity_ref, v.field_code) for v in result}
    missing = [
        FieldValueInput(
            entity_kind=kind,
            entity_ref=ref,
            field_code=code,
            status=DataStatus.PARTIAL,
            status_reason=FIELD_REQUIRED,
        )
        for (kind, ref) in sorted({(v.entity_kind, v.entity_ref) for v in result})
        for code in REQUIRED_FIELDS.get(kind, ())
        if (kind, ref, code) not in present
    ]
    return tuple(result + missing)


def _with_status(v: FieldValueInput, status: DataStatus, reason: str) -> FieldValueInput:
    return FieldValueInput(
        entity_kind=v.entity_kind,
        entity_ref=v.entity_ref,
        field_code=v.field_code,
        value_numeric=v.value_numeric,
        value_text=v.value_text,
        value_date=v.value_date,
        currency=v.currency,
        status=status,
        status_reason=reason,
    )


def parse_snapshot_payload(raw: str) -> dict:
    """Parse the raw snapshot content; adapters receive only valid JSON dicts."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogError(SNAPSHOT_INVALID, f"snapshot content is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise CatalogError(SNAPSHOT_INVALID, "snapshot content must be a JSON object")
    return payload


def require_fields(payload: dict, fields: tuple[str, ...], context: str) -> None:
    missing = [name for name in fields if payload.get(name) is None]
    if missing:
        raise CatalogError(FIELD_REQUIRED, f"{context}: missing {', '.join(missing)}")
