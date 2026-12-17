"""Additive experiment-spec integration with the strategy catalog."""

import pytest
from pydantic import ValidationError

from vectorx.experiments.spec import parse_experiment_spec
from vectorx.experiments.sweep import SweepSpec


def test_snapshot_data_spec_is_valid():
    spec = parse_experiment_spec(
        {
            "type": "historical_backtest",
            "name": "snapshot",
            "data": {
                "source": "snapshot",
                "snapshot_id": 12,
                "symbol": "BTCUSDT",
                "timeframe": "1h",
            },
            "strategy": {
                "type": "buy_and_hold",
                "version": 1,
                "stop_loss_pct": 0.01,
            },
            "portfolio": {"initial_capital": 1000, "risk_per_trade": 0.01},
        }
    )

    assert spec.data.source == "snapshot"
    assert spec.data.snapshot_id == 12
    assert spec.data.path is None
    assert spec.strategy.version == 1


def test_snapshot_data_spec_rejects_missing_and_mixed_source_fields():
    base = {
        "type": "historical_backtest",
        "name": "snapshot",
        "strategy": {
            "type": "buy_and_hold",
            "version": 1,
            "stop_loss_pct": 0.01,
        },
        "portfolio": {"initial_capital": 1000, "risk_per_trade": 0.01},
    }

    with pytest.raises(ValidationError, match="snapshot_id is required"):
        parse_experiment_spec(
            {**base, "data": {"source": "snapshot", "symbol": "BTCUSDT", "timeframe": "1h"}}
        )
    with pytest.raises(ValidationError, match="path must not be set"):
        parse_experiment_spec(
            {
                **base,
                "data": {
                    "source": "snapshot",
                    "snapshot_id": 12,
                    "path": "data.csv",
                    "symbol": "BTCUSDT",
                    "timeframe": "1h",
                },
            }
        )


def test_unknown_strategy_version_is_rejected_at_spec_validation():
    with pytest.raises(ValidationError, match="unknown strategy version"):
        parse_experiment_spec(
            {
                "type": "historical_backtest",
                "name": "snapshot",
                "data": {
                    "source": "snapshot",
                    "snapshot_id": 12,
                    "symbol": "BTCUSDT",
                    "timeframe": "1h",
                },
                "strategy": {
                    "type": "buy_and_hold",
                    "version": 99,
                    "stop_loss_pct": 0.01,
                },
                "portfolio": {"initial_capital": 1000, "risk_per_trade": 0.01},
            }
        )


def test_sweep_cannot_replace_the_explicit_data_source():
    with pytest.raises(ValidationError, match="data source fields cannot be swept"):
        SweepSpec(
            hypothesis="source sweep",
            base={"type": "historical_backtest"},
            grid={"data.snapshot_id": [1, 2]},
        )
