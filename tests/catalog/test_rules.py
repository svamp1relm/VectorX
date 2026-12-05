"""Versioned tax/tariff rules tests (stage 2, step 7): selection by
calculation date; a regime change creates a new version and the old rule
still serves old dates."""

from datetime import UTC, date, datetime

from vectorx.catalog.models import TariffRule, TaxRule
from vectorx.catalog.rules import select_tariff_rule, select_tax_rule


def _tax_rule(version: str, valid_from: date, valid_to: date | None = None) -> TaxRule:
    return TaxRule(
        id=0,
        kind="deposit_ndfl",
        jurisdiction="RU",
        rule_version=version,
        valid_from=valid_from,
        valid_to=valid_to,
        payload={"version": version},
        snapshot_id=1,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_old_date_uses_old_rule_version():
    rules = [
        _tax_rule("2024", date(2024, 1, 1), date(2025, 1, 1)),
        _tax_rule("2025", date(2025, 1, 1)),
    ]
    rule = select_tax_rule(rules, "deposit_ndfl", "RU", date(2024, 6, 1))
    assert rule is not None and rule.rule_version == "2024"
    rule = select_tax_rule(rules, "deposit_ndfl", "RU", date(2025, 6, 1))
    assert rule is not None and rule.rule_version == "2025"


def test_no_effective_rule_returns_none():
    rules = [_tax_rule("2025", date(2025, 1, 1))]
    assert select_tax_rule(rules, "deposit_ndfl", "RU", date(2024, 6, 1)) is None
    assert select_tax_rule(rules, "other_kind", "RU", date(2025, 6, 1)) is None
    assert select_tax_rule(rules, "deposit_ndfl", "KZ", date(2025, 6, 1)) is None


def test_valid_to_boundary_is_exclusive():
    rules = [
        _tax_rule("2024", date(2024, 1, 1), date(2025, 1, 1)),
        _tax_rule("2025", date(2025, 1, 1)),
    ]
    rule = select_tax_rule(rules, "deposit_ndfl", "RU", date(2025, 1, 1))
    assert rule is not None and rule.rule_version == "2025"


def test_tariff_rule_selection():
    rules = [
        TariffRule(
            id=1,
            subject_kind="broker_fee",
            subject_ref="BrokerA",
            rule_version="v1",
            valid_from=date(2025, 1, 1),
            valid_to=date(2025, 7, 1),
            payload={"fee": "0.003"},
            snapshot_id=1,
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
        ),
        TariffRule(
            id=2,
            subject_kind="broker_fee",
            subject_ref="BrokerA",
            rule_version="v2",
            valid_from=date(2025, 7, 1),
            valid_to=None,
            payload={"fee": "0.002"},
            snapshot_id=2,
            created_at=datetime(2025, 7, 1, tzinfo=UTC),
        ),
    ]
    assert select_tariff_rule(rules, "broker_fee", "BrokerA", date(2025, 3, 1)).rule_version == "v1"
    assert select_tariff_rule(rules, "broker_fee", "BrokerA", date(2025, 8, 1)).rule_version == "v2"
    assert select_tariff_rule(rules, "broker_fee", "BrokerB", date(2025, 8, 1)) is None
