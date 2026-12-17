"""Experiment batch and parameter sweep routes."""

from fastapi import APIRouter, Depends, HTTPException

from api.data_paths import secure_experiment_spec
from api.dependencies import AuthContext, get_auth_context, get_repository, get_research_service
from api.research_runtime import run_experiment_with_research
from api.serialization import (
    batch_detail_to_dict,
    batch_summary_to_dict,
    experiment_summary_to_dict,
)
from vectorx.experiments.sweep import SweepSpec, generate_sweep_specs
from vectorx.research.service import ResearchService
from vectorx.storage.postgres.repository import PostgresExperimentRepository

router = APIRouter()


def _get_batch_or_404(
    batch_id: int, repo: PostgresExperimentRepository, owner_id: int | None = None
):
    batch = repo.get_batch(batch_id, owner_id=owner_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="batch not found")
    return batch


def _batch_detail(
    batch, repo: PostgresExperimentRepository, owner_id: int | None = None
) -> dict:
    experiments = []
    for experiment_id in batch.experiment_ids:
        result = repo.get_experiment_summary(experiment_id, owner_id=owner_id)
        if result is not None:
            experiments.append(experiment_summary_to_dict(experiment_id, result))
    return batch_detail_to_dict(batch, experiments)


@router.post("/batches", status_code=201)
def create_batch(
    sweep: SweepSpec,
    repo: PostgresExperimentRepository = Depends(get_repository),
    auth: AuthContext = Depends(get_auth_context),
    research_service: ResearchService = Depends(get_research_service),
) -> dict:
    specs = generate_sweep_specs(sweep)
    results = tuple(
        run_experiment_with_research(
            secure_experiment_spec(spec),
            research_service,
            owner_scope=auth.owner_scope,
        )
        for spec in specs
    )
    batch_id = repo.save_batch_with_experiments(
        hypothesis=sweep.hypothesis,
        notes=sweep.notes,
        results=results,
        owner_id=auth.owner_id_on_create,
    )
    batch = _get_batch_or_404(batch_id, repo, auth.owner_scope)
    return _batch_detail(batch, repo, auth.owner_scope)


@router.get("/batches")
def list_batches(
    repo: PostgresExperimentRepository = Depends(get_repository),
    auth: AuthContext = Depends(get_auth_context),
) -> list[dict]:
    return [
        batch_summary_to_dict(batch) for batch in repo.list_batches(owner_id=auth.owner_scope)
    ]


@router.get("/batches/{batch_id}")
def get_batch(
    batch_id: int,
    repo: PostgresExperimentRepository = Depends(get_repository),
    auth: AuthContext = Depends(get_auth_context),
) -> dict:
    batch = _get_batch_or_404(batch_id, repo, auth.owner_scope)
    return _batch_detail(batch, repo, auth.owner_scope)
