"""Adapter registry and recorded admissions (stage 2, steps 2–3).

Only admitted sources have adapters; SRC-002 (MOEX) is deliberately absent —
no contractual rights confirmation, the gap is registered and not worked
around (`05-sources.md` section 5). Admissions mirror
`docs/stage-2/02-source-admission.md`.
"""

from vectorx.catalog.adapters.base import Admission, SourceAdapter
from vectorx.catalog.adapters.cbr_key_rate import SOURCE_CODE as CBR_KEY_RATE_CODE
from vectorx.catalog.adapters.cbr_key_rate import CbrKeyRateAdapter
from vectorx.catalog.adapters.cbr_metals import SOURCE_CODE as CBR_METALS_CODE
from vectorx.catalog.adapters.cbr_metals import CbrMetalPricesAdapter
from vectorx.catalog.adapters.user_snapshot import SOURCE_CODE as USER_SNAPSHOT_CODE
from vectorx.catalog.adapters.user_snapshot import UserSnapshotAdapter

ADMISSIONS: dict[str, Admission] = {
    USER_SNAPSHOT_CODE: Admission(
        source_code=USER_SNAPSHOT_CODE,
        rights="Data owner is the platform user; no external restrictions.",
        rate_limits="not applicable (explicit local import)",
        retry_timeout="not applicable (synchronous local import)",
        response_schema="user snapshot JSON v1 (adapters/user_snapshot.py docstring)",
        freshness_days=None,
        quarantine_rules=("value_ranges", "ask_bid_order", "document_contradiction"),
    ),
    CBR_KEY_RATE_CODE: Admission(
        source_code=CBR_KEY_RATE_CODE,
        rights="Official CBR key rate series; verified file import, no scraping.",
        rate_limits="not applicable (manual verified import)",
        retry_timeout="not applicable",
        response_schema='{"series": [{"date": "YYYY-MM-DD", "rate": "decimal"}], ...}',
        freshness_days=None,
        quarantine_rules=("rate_range", "unique_dates"),
    ),
    CBR_METALS_CODE: Admission(
        source_code=CBR_METALS_CODE,
        rights="Official CBR accounting prices; reference context only, never ask/bid.",
        rate_limits="not applicable (manual verified import)",
        retry_timeout="not applicable",
        response_schema='{"series": [{"date": "YYYY-MM-DD", "metal": "XAU", "price": "decimal"}]}',
        freshness_days=None,
        quarantine_rules=("price_range", "unique_date_metal"),
    ),
}

_ADAPTERS: dict[str, SourceAdapter] = {
    USER_SNAPSHOT_CODE: UserSnapshotAdapter(),
    CBR_KEY_RATE_CODE: CbrKeyRateAdapter(),
    CBR_METALS_CODE: CbrMetalPricesAdapter(),
}

# Sources served by the user snapshot adapter as verified manual input until
# their own admission is confirmed (`docs/stage-2-plan.md` step 3).
MANUAL_INPUT_SOURCES = frozenset({"SRC-001", "SRC-003", "SRC-005"})


def get_adapter(source_code: str) -> SourceAdapter | None:
    if source_code in MANUAL_INPUT_SOURCES:
        return _ADAPTERS[USER_SNAPSHOT_CODE]
    return _ADAPTERS.get(source_code)


def get_admission(source_code: str) -> Admission | None:
    if source_code in MANUAL_INPUT_SOURCES:
        return ADMISSIONS[USER_SNAPSHOT_CODE]
    return ADMISSIONS.get(source_code)
