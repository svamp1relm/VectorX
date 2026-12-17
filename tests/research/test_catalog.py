"""Strategy catalog contract tests."""

import pytest

from vectorx.research.catalog import (
    STRATEGY_CATALOG_VERSION,
    get_strategy_version,
    list_strategy_versions,
)


def test_catalog_contains_one_version_of_every_existing_strategy():
    versions = list_strategy_versions()

    assert STRATEGY_CATALOG_VERSION == 1
    assert {(item.strategy_type, item.version) for item in versions} == {
        ("moving_average_crossover", 1),
        ("buy_and_hold", 1),
        ("random_entry", 1),
        ("breakout", 1),
    }
    assert all(item.costs for item in versions)
    assert all(item.risks for item in versions)


def test_unknown_strategy_version_is_rejected():
    with pytest.raises(ValueError, match="unknown strategy version"):
        get_strategy_version("moving_average_crossover", 99)
