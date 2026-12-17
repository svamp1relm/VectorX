"""Run research specs while resolving stored snapshots for HTTP callers."""

from vectorx.experiments.runner import run_experiment
from vectorx.experiments.spec import ExperimentSpec, HistoricalBacktestExperimentSpec
from vectorx.research.service import ResearchService


def load_market_data_for_spec(
    spec: HistoricalBacktestExperimentSpec,
    service: ResearchService,
    *,
    owner_scope: int | None,
):
    if spec.data.source != "snapshot":
        return None
    loaded = service.load_market_snapshot(spec.data.snapshot_id, owner_scope=owner_scope)
    return loaded.market_data, loaded.data_version


def run_experiment_with_research(
    spec: ExperimentSpec,
    service: ResearchService,
    *,
    owner_scope: int | None,
):
    loaded = (
        load_market_data_for_spec(spec, service, owner_scope=owner_scope)
        if isinstance(spec, HistoricalBacktestExperimentSpec)
        else None
    )
    if loaded is None:
        return run_experiment(spec)
    market_data, data_version = loaded
    return run_experiment(spec, market_data=market_data, data_version=data_version)
