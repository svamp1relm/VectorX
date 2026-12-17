"""Versioned strategy catalog metadata (stage 6).

The catalog describes existing execution implementations; it does not contain
another simulation pipeline. Version 1 is the current implementation of each
strategy already dispatched by `vectorx.experiments.runner`.
"""

from collections.abc import Mapping
from dataclasses import dataclass

STRATEGY_CATALOG_VERSION = 1


@dataclass(frozen=True, slots=True)
class StrategyVersion:
    """One publishable strategy version and its research-facing contract."""

    strategy_type: str
    version: int
    title: str
    logic: str
    parameters: tuple[str, ...]
    restrictions: tuple[str, ...]
    supported_markets: tuple[str, ...]
    costs: str
    benchmark: bool
    risks: tuple[str, ...]


STRATEGY_VERSIONS: Mapping[tuple[str, int], StrategyVersion] = {
    ("moving_average_crossover", 1): StrategyVersion(
        strategy_type="moving_average_crossover",
        version=1,
        title="Moving Average Crossover",
        logic="Enters when the fast moving average crosses the slow moving average; exits on the opposite cross.",
        parameters=("fast_period", "slow_period", "stop_loss_pct"),
        restrictions=("slow_period must be greater than fast_period",),
        supported_markets=("equities", "crypto"),
        costs="Commission and slippage are explicit portfolio inputs; defaults are zero only when the user leaves them unset in the spec.",
        benchmark=False,
        risks=("Historical result only", "Stop-loss percentage normalizes R and is not executed", "No forecast of future returns"),
    ),
    ("buy_and_hold", 1): StrategyVersion(
        strategy_type="buy_and_hold",
        version=1,
        title="Buy and Hold",
        logic="Buys at the first executable open and holds until the final exit rule.",
        parameters=("stop_loss_pct",),
        restrictions=("Reference benchmark", "No parameter sweep automation"),
        supported_markets=("equities", "crypto"),
        costs="Commission and slippage are explicit portfolio inputs.",
        benchmark=True,
        risks=("Benchmark result only", "Stop-loss percentage normalizes R and is not executed", "No forecast of future returns"),
    ),
    ("random_entry", 1): StrategyVersion(
        strategy_type="random_entry",
        version=1,
        title="Random Entry",
        logic="Random entries and exits generated from the experiment seed.",
        parameters=("stop_loss_pct", "entry_probability", "exit_probability"),
        restrictions=("Seeded reference benchmark", "Not a market model"),
        supported_markets=("equities", "crypto"),
        costs="Commission and slippage are explicit portfolio inputs.",
        benchmark=True,
        risks=("Random benchmark", "Useful only as a control comparison", "No forecast of future returns"),
    ),
    ("breakout", 1): StrategyVersion(
        strategy_type="breakout",
        version=1,
        title="Breakout",
        logic="Enters after an upward breakout over the entry lookback and exits after a downward breakout over the exit lookback.",
        parameters=("entry_lookback", "exit_lookback", "stop_loss_pct"),
        restrictions=("Lookback periods must fit within the loaded data",),
        supported_markets=("equities", "crypto"),
        costs="Commission and slippage are explicit portfolio inputs.",
        benchmark=False,
        risks=("Historical result only", "Stop-loss percentage normalizes R and is not executed", "No forecast of future returns"),
    ),
}


def list_strategy_versions() -> tuple[StrategyVersion, ...]:
    return tuple(STRATEGY_VERSIONS.values())


def get_strategy_version(strategy_type: str, version: int) -> StrategyVersion:
    try:
        return STRATEGY_VERSIONS[(strategy_type, version)]
    except KeyError as exc:
        available = ", ".join(f"{key[0]} v{key[1]}" for key in STRATEGY_VERSIONS)
        raise ValueError(f"unknown strategy version: {strategy_type} v{version}; available: {available}") from exc


def validate_strategy_version(strategy_type: str, version: int) -> StrategyVersion:
    return get_strategy_version(strategy_type, version)
