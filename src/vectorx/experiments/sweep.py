"""SweepSpec/generate_sweep_specs: one research hypothesis x parameter grid
-> N concrete `ExperimentSpec` (Фаза 18c).

A pure function: no execution (`run_experiment` is reused unchanged for
each generated spec) and no storage. Every generated spec forces
`storage.store_trades=true` — batch experiments always keep raw trades,
since the statistical toolkit (Фаза 19) and robustness/OOS (Фазы 20-21)
cannot work on a batch without them.
"""

from itertools import product
from math import prod
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

from vectorx.core.errors import ExperimentTooLargeError, InvalidModelParametersError
from vectorx.experiments.spec import ExperimentSpec, MonteCarloExperimentSpec, parse_experiment_spec

MAX_BATCH_EXPERIMENTS = 100
"""Resource guard on the number of ExperimentSpec one sweep may generate."""

MAX_BATCH_OPERATIONS = 2_000_000
"""Aggregate Monte Carlo trade budget across all experiments in one sweep."""


class SweepSpec(BaseModel):
    """One research hypothesis: a base spec payload plus a parameter grid.

    `base` is a raw dict in the same shape as an `ExperimentSpec` YAML/JSON
    payload; `grid` maps dotted field paths (e.g. `"strategy.fast_period"`)
    to the list of values to sweep over. The cartesian product of `grid`'s
    values, applied on top of `base`, is what `generate_sweep_specs` expands.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    hypothesis: str
    notes: str | None = None
    base: dict[str, Any]
    grid: dict[str, list[Any]] = {}

    @model_validator(mode="after")
    def _validate_grid_paths(self) -> "SweepSpec":
        if any(key == "data" or key.startswith("data.") for key in self.grid):
            raise ValueError("data source fields cannot be swept; use one explicit base source")
        return self


def _set_dotted(payload: dict[str, Any], dotted_key: str, value: Any) -> dict[str, Any]:
    """Return a copy of `payload` with `dotted_key` (e.g. "a.b.c") overridden."""
    result = dict(payload)
    *parents, leaf = dotted_key.split(".")
    cursor = result
    for part in parents:
        cursor[part] = dict(cursor.get(part, {}))
        cursor = cursor[part]
    cursor[leaf] = value
    return result


def generate_sweep_specs(sweep: SweepSpec) -> tuple[ExperimentSpec, ...]:
    """Expand `sweep.grid`'s cartesian product over `sweep.base` into concrete specs."""
    keys = list(sweep.grid.keys())
    value_lists = [sweep.grid[key] for key in keys]
    if any(not values for values in value_lists):
        raise InvalidModelParametersError("sweep grid values must not be empty")

    combination_count = prod((len(values) for values in value_lists), start=1)
    if combination_count > MAX_BATCH_EXPERIMENTS:
        raise ExperimentTooLargeError(
            f"sweep would generate {combination_count} experiments, exceeding the "
            f"limit of {MAX_BATCH_EXPERIMENTS}"
        )

    base_name = sweep.base.get("name", sweep.hypothesis)
    specs = []
    combinations = product(*value_lists) if keys else [()]
    for index, combo in enumerate(combinations):
        payload = dict(sweep.base)
        for key, value in zip(keys, combo, strict=True):
            payload = _set_dotted(payload, key, value)
        payload = _set_dotted(payload, "name", f"{base_name}_{index}")
        payload = _set_dotted(payload, "storage.store_trades", True)
        specs.append(parse_experiment_spec(payload))

    operation_count = sum(
        spec.runs * spec.model.n_trades
        for spec in specs
        if isinstance(spec, MonteCarloExperimentSpec)
    )
    if operation_count > MAX_BATCH_OPERATIONS:
        raise ExperimentTooLargeError(
            f"sweep would execute {operation_count} Monte Carlo trades, exceeding the "
            f"aggregate limit of {MAX_BATCH_OPERATIONS}"
        )

    return tuple(specs)
