"""CLI (`vectorx run <config.yaml>`). MVP CLI always requires PostgreSQL —
there is no in-memory/dry-run mode.
"""

import sys
from io import StringIO

import pytest

from vectorx.cli import main
from vectorx.identity.errors import SessionInvalidError
from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository
from vectorx.storage.postgres.repository import PostgresExperimentRepository

VALID_YAML = """
name: expectancy_test
seed: 42
runs: 5

model:
  p_win: 0.55
  win_r: 2.0
  loss_r: -1.0
  n_trades: 20

portfolio:
  initial_capital: 10000
  risk_per_trade: 0.01
"""


def _write_spec(tmp_path, text: str = VALID_YAML):
    path = tmp_path / "spec.yaml"
    path.write_text(text)
    return path


def test_run_requires_database_url(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("VECTORX_DATABASE_URL", raising=False)
    config_path = _write_spec(tmp_path)

    with pytest.raises(SystemExit) as exc_info:
        main(["run", str(config_path)])

    assert exc_info.value.code != 0
    assert "VECTORX_DATABASE_URL" in str(exc_info.value)


def test_missing_postgres_extra_gives_clear_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("VECTORX_DATABASE_URL", "postgresql+psycopg://fake/fake")
    monkeypatch.setitem(sys.modules, "vectorx.storage.postgres.repository", None)
    config_path = _write_spec(tmp_path)

    with pytest.raises(SystemExit) as exc_info:
        main(["run", str(config_path)])

    assert exc_info.value.code == 1
    assert "postgres" in capsys.readouterr().err.lower()


def test_run_persists_experiment_and_prints_summary(
    clean_postgres_engine, tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("VECTORX_DATABASE_URL", str(clean_postgres_engine.url))
    config_path = _write_spec(tmp_path)

    exit_code = main(["run", str(config_path)])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "experiment_id:" in out
    assert "name: expectancy_test" in out
    assert "runs: 5" in out

    experiment_id = int(out.splitlines()[0].split(":")[1].strip())
    repository = PostgresExperimentRepository(clean_postgres_engine)
    stored = repository.get_experiment(experiment_id)
    assert stored is not None
    assert stored.name == "expectancy_test"
    assert stored.runs == 5


def test_running_same_seed_twice_gives_same_metrics_in_db(
    clean_postgres_engine, tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("VECTORX_DATABASE_URL", str(clean_postgres_engine.url))
    config_path = _write_spec(tmp_path)
    repository = PostgresExperimentRepository(clean_postgres_engine)

    main(["run", str(config_path)])
    first_id = int(capsys.readouterr().out.splitlines()[0].split(":")[1].strip())

    main(["run", str(config_path)])
    second_id = int(capsys.readouterr().out.splitlines()[0].split(":")[1].strip())

    first = repository.get_experiment(first_id)
    second = repository.get_experiment(second_id)

    assert first.summary == second.summary
    assert [r.metrics for r in first.run_results] == [r.metrics for r in second.run_results]


def test_jobs_run_due_requires_database_url(monkeypatch):
    monkeypatch.delenv("VECTORX_DATABASE_URL", raising=False)

    with pytest.raises(SystemExit) as exc_info:
        main(["jobs", "run-due"])

    assert exc_info.value.code != 0
    assert "VECTORX_DATABASE_URL" in str(exc_info.value)


def test_jobs_run_due_executes_periodic_jobs_and_is_idempotent(
    clean_postgres_engine, monkeypatch, capsys
):
    monkeypatch.setenv("VECTORX_DATABASE_URL", str(clean_postgres_engine.url))

    assert main(["jobs", "run-due"]) == 0
    first = capsys.readouterr().out
    # audit_retention + session_cleanup + balance_eval +
    # savings_notification_eval (pilot step 4)
    assert "claimed: 4" in first
    assert "done: 4" in first

    assert main(["jobs", "run-due"]) == 0
    second = capsys.readouterr().out
    assert "claimed: 0" in second


def test_savings_pilot_seed_demo_is_idempotent(
    clean_postgres_engine, monkeypatch, capsys
):
    monkeypatch.setenv("VECTORX_DATABASE_URL", str(clean_postgres_engine.url))

    assert main(["savings-pilot", "seed-demo"]) == 0
    first = capsys.readouterr().out
    assert "snapshot_id: 1" in first
    assert "published_terms: 3" in first
    assert "demo: true" in first

    assert main(["savings-pilot", "seed-demo"]) == 0
    second = capsys.readouterr().out
    assert "snapshot_id: 1" in second
    assert "published_terms: 3" in second


def test_identity_operator_cli_bootstraps_grants_and_revokes_access(
    clean_postgres_engine, monkeypatch, capsys
):
    monkeypatch.setenv("VECTORX_DATABASE_URL", str(clean_postgres_engine.url))

    monkeypatch.setattr(sys, "stdin", StringIO("operator-password-123\n"))
    assert (
        main(
            [
                "identity",
                "bootstrap-admin",
                "--email",
                "operator@example.com",
                "--password-stdin",
            ]
        )
        == 0
    )
    capsys.readouterr()

    monkeypatch.setenv("VECTORX_OPERATOR_EMAIL", "operator@example.com")
    monkeypatch.setenv("VECTORX_OPERATOR_PASSWORD", "operator-password-123")
    monkeypatch.setattr(sys, "stdin", StringIO("password456\n"))
    assert (
        main(
            [
                "identity",
                "grant-access",
                "--email",
                "participant@example.com",
                "--password-stdin",
            ]
        )
        == 0
    )
    granted = capsys.readouterr().out
    assert "email: participant@example.com" in granted
    assert "role: user" in granted

    service = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    _, token = service.login("participant@example.com", "password456")

    assert (
        main(["identity", "revoke-sessions", "--email", "participant@example.com"]) == 0
    )
    revoked = capsys.readouterr().out
    assert "active_sessions_revoked: 1" in revoked
    with pytest.raises(SessionInvalidError):
        service.authenticate(token)
