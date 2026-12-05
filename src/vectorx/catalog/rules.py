"""Versioned tax and tariff rules (stage 2, step 7).

Rules are selected by the calculation date: yesterday's rate is never
applied to a past tax year, and a regime change creates a new version row —
old calculations are not silently rewritten (`05-sources.md` section 4).
"""

from collections.abc import Sequence
from datetime import date

from vectorx.catalog.models import TariffRule, TaxRule


def select_by_date[R: (TaxRule, TariffRule)](rules: Sequence[R], on_date: date) -> R | None:
    """The rule effective on `on_date`: latest `valid_from <= on_date` with an
    open or covering `valid_to`. Ties resolve deterministically by
    `rule_version` so repeated reads are stable."""
    effective = [
        rule
        for rule in rules
        if rule.valid_from <= on_date and (rule.valid_to is None or on_date < rule.valid_to)
    ]
    if not effective:
        return None
    return max(effective, key=lambda rule: (rule.valid_from, rule.rule_version))


def select_tax_rule(
    rules: Sequence[TaxRule], kind: str, jurisdiction: str, on_date: date
) -> TaxRule | None:
    return select_by_date(
        [r for r in rules if r.kind == kind and r.jurisdiction == jurisdiction], on_date
    )


def select_tariff_rule(
    rules: Sequence[TariffRule], subject_kind: str, subject_ref: str, on_date: date
) -> TariffRule | None:
    return select_by_date(
        [r for r in rules if r.subject_kind == subject_kind and r.subject_ref == subject_ref],
        on_date,
    )
