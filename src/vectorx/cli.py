"""`vectorx run <config.yaml>` — the MVP CLI.

Runs an experiment without any API/UI and always persists it to PostgreSQL:
there is no in-memory/dry-run mode in the MVP, so a missing
`VECTORX_DATABASE_URL` or a missing `[postgres]` extra are both hard errors,
not silent fallbacks.
"""

import argparse
import os
import sys
from getpass import getpass
from pathlib import Path

from vectorx.experiments.runner import run_experiment
from vectorx.experiments.spec import load_experiment_spec
from vectorx.identity.errors import IdentityError
from vectorx.identity.models import Role


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vectorx")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run an experiment from a YAML spec")
    run_parser.add_argument("config", type=Path, help="Path to the experiment YAML file")

    jobs_parser = subparsers.add_parser("jobs", help="Background maintenance jobs (stage 1, step 7)")
    jobs_subparsers = jobs_parser.add_subparsers(dest="jobs_command", required=True)
    run_due_parser = jobs_subparsers.add_parser(
        "run-due", help="Run due background jobs once and exit (for cron/systemd timers)"
    )
    run_due_parser.add_argument("--limit", type=int, default=10, help="Max jobs per pass")

    savings_parser = subparsers.add_parser(
        "savings-pilot", help="Closed savings pilot utilities"
    )
    savings_subparsers = savings_parser.add_subparsers(
        dest="savings_command", required=True
    )
    seed_demo_parser = savings_subparsers.add_parser(
        "seed-demo", help="Import and publish the isolated synthetic deposit catalog"
    )
    seed_demo_parser.add_argument(
        "--file",
        type=Path,
        default=Path("configs/savings-pilot/demo-deposit-catalog.json"),
        help="Raw demo snapshot JSON",
    )

    identity_parser = subparsers.add_parser(
        "identity", help="Closed-pilot identity operations (operator surface)"
    )
    identity_subparsers = identity_parser.add_subparsers(
        dest="identity_command", required=True
    )

    bootstrap_admin_parser = identity_subparsers.add_parser(
        "bootstrap-admin", help="Create the first admin when no admin exists"
    )
    bootstrap_admin_parser.add_argument("--email", required=True)
    bootstrap_admin_parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the new password from stdin (for isolated automation only)",
    )

    grant_access_parser = identity_subparsers.add_parser(
        "grant-access", help="Create a participant account"
    )
    grant_access_parser.add_argument("--email", required=True)
    grant_access_parser.add_argument("--role", choices=("user", "admin"), default="user")
    grant_access_parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the participant password from stdin (for isolated automation only)",
    )
    grant_access_parser.add_argument(
        "--operator-email", help="Admin email (or VECTORX_OPERATOR_EMAIL)"
    )

    reset_password_parser = identity_subparsers.add_parser(
        "reset-password", help="Reset a password after identity verification"
    )
    reset_password_parser.add_argument("--email", required=True)
    reset_password_parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the new password from stdin (for isolated automation only)",
    )
    reset_password_parser.add_argument(
        "--operator-email", help="Admin email (or VECTORX_OPERATOR_EMAIL)"
    )

    revoke_sessions_parser = identity_subparsers.add_parser(
        "revoke-sessions", help="Revoke all active sessions of one user"
    )
    revoke_sessions_parser.add_argument("--email", required=True)
    revoke_sessions_parser.add_argument(
        "--operator-email", help="Admin email (or VECTORX_OPERATOR_EMAIL)"
    )

    set_active_parser = identity_subparsers.add_parser(
        "set-active", help="Activate or deactivate one user"
    )
    set_active_parser.add_argument("--email", required=True)
    set_active_parser.add_argument(
        "--active", choices=("true", "false"), required=True
    )
    set_active_parser.add_argument(
        "--operator-email", help="Admin email (or VECTORX_OPERATOR_EMAIL)"
    )

    list_sessions_parser = identity_subparsers.add_parser(
        "list-sessions", help="Show session metadata without token digests"
    )
    list_sessions_parser.add_argument("--email", required=True)
    list_sessions_parser.add_argument(
        "--operator-email", help="Admin email (or VECTORX_OPERATOR_EMAIL)"
    )

    return parser


def _require_database_url() -> str:
    db_url = os.environ.get("VECTORX_DATABASE_URL")
    if not db_url:
        raise SystemExit(
            "VECTORX_DATABASE_URL is not set. The MVP CLI always persists to "
            "PostgreSQL — set VECTORX_DATABASE_URL "
            "(e.g. postgresql+psycopg://user@host/db) and try again."
        )
    return db_url


def _read_stdin_password() -> str:
    password = sys.stdin.readline().rstrip("\r\n")
    if not password:
        raise SystemExit("empty password supplied on stdin")
    return password


def _prompt_password(*, confirm: bool = False) -> str:
    password = getpass("Password: ")
    if not password:
        raise SystemExit("password must not be empty")
    if confirm:
        repeated = getpass("Repeat password: ")
        if password != repeated:
            raise SystemExit("passwords do not match")
    return password


def _operator_credentials(operator_email: str | None) -> tuple[str, str]:
    email = operator_email or os.environ.get("VECTORX_OPERATOR_EMAIL")
    if not email:
        email = input("Operator email: ").strip()
    password = os.environ.get("VECTORX_OPERATOR_PASSWORD")
    if not password:
        password = getpass("Operator password: ")
    return email, password


def _identity_command_runner():
    db_url = _require_database_url()

    try:
        from sqlalchemy import create_engine

        from vectorx.identity.service import IdentityService
        from vectorx.storage.postgres.identity_repository import (
            PostgresIdentityRepository,
        )
    except ImportError as exc:
        print(
            "PostgreSQL support is not installed. Install it with: "
            "pip install -e '.[postgres]'",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    engine = create_engine(db_url)

    def run(action):
        try:
            return action(IdentityService(PostgresIdentityRepository(engine)))
        finally:
            engine.dispose()

    return run


def _run_command(config_path: Path) -> int:
    db_url = _require_database_url()

    try:
        from sqlalchemy import create_engine

        from vectorx.storage.postgres.repository import PostgresExperimentRepository
    except ImportError as exc:
        print(
            "PostgreSQL support is not installed. Install it with: "
            "pip install -e '.[postgres]'",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    spec = load_experiment_spec(config_path)
    result = run_experiment(spec)

    engine = create_engine(db_url)
    try:
        experiment_id = PostgresExperimentRepository(engine).save_experiment(result)
    finally:
        engine.dispose()

    summary = result.summary
    print(f"experiment_id: {experiment_id}")
    print(f"name: {result.name}")
    print(f"seed: {result.seed}")
    print(f"runs: {result.runs}")
    print(f"status: {result.status}")
    print(f"duration: {result.duration:.3f}s")
    print(f"mean_total_return: {summary.mean_total_return:.6f}")
    print(f"median_total_return: {summary.median_total_return:.6f}")
    print(f"stdev_total_return: {summary.stdev_total_return:.6f}")
    print(f"p_negative: {summary.p_negative:.4f}")
    print(f"p_ruined: {summary.p_ruined:.4f}")

    return 0


def _build_connections_service(engine):
    """Wire the read-only connection sync (stage 4, S2.4) when token
    encryption is configured; without VECTORX_SECRET_KEY the job type is
    simply not registered."""
    from vectorx.accounts.connections import (
        ConnectionsService,
        default_provider_registry,
    )
    from vectorx.security.secrets import SecretKeyError, cipher_from_env
    from vectorx.storage.postgres.account_repository import PostgresAccountsRepository

    try:
        cipher = cipher_from_env()
    except SecretKeyError:
        return None
    return ConnectionsService(
        PostgresAccountsRepository(engine), default_provider_registry(), cipher
    )


def _build_balance_service(engine):
    """Wire the target-balance contour (stage 5) for the daily `balance_eval`
    job: deviation signals of every active config."""
    from vectorx.balance.service import BalanceService
    from vectorx.catalog.service import CatalogService
    from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
    from vectorx.storage.postgres.balance_repository import PostgresBalanceRepository
    from vectorx.storage.postgres.catalog_repository import PostgresCatalogRepository

    return BalanceService(
        PostgresBalanceRepository(engine),
        PostgresAccountsRepository(engine),
        tax_rules=CatalogService(PostgresCatalogRepository(engine)),
    )


def _build_savings_notification_service(engine):
    """Wire the pilot's in-app maturity reminder evaluation."""
    from vectorx.savings.notifications import SavingsNotificationService
    from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
    from vectorx.storage.postgres.savings_repository import (
        PostgresSavingsNotificationRepository,
    )

    return SavingsNotificationService(
        PostgresSavingsNotificationRepository(engine),
        PostgresAccountsRepository(engine),
    )


def _jobs_run_due_command(limit: int) -> int:
    db_url = _require_database_url()

    try:
        from sqlalchemy import create_engine

        from vectorx.jobs.handlers import build_default_runner
        from vectorx.storage.postgres.job_repository import PostgresJobRepository
    except ImportError as exc:
        print(
            "PostgreSQL support is not installed. Install it with: "
            "pip install -e '.[postgres]'",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    engine = create_engine(db_url)
    try:
        connections = _build_connections_service(engine)
        summary = build_default_runner(
            PostgresJobRepository(engine),
            connections=connections,
            balance=_build_balance_service(engine),
            savings_notifications=_build_savings_notification_service(engine),
        ).run_due(limit=limit)
    finally:
        engine.dispose()

    print(f"claimed: {summary.claimed}")
    print(f"done: {summary.done}")
    print(f"retried: {summary.retried}")
    print(f"failed: {summary.failed}")
    for error in summary.errors:
        print(f"error: {error}")

    return 0


def _seed_savings_demo_command(path: Path) -> int:
    """Seed the isolated demo catalog; never allowed in staging/production."""
    from vectorx.environments import Environment, current_environment

    if current_environment() not in (Environment.DEVELOPMENT, Environment.TEST):
        raise SystemExit(
            "savings-pilot seed-demo is available only in development/test environments"
        )
    db_url = _require_database_url()

    try:
        from sqlalchemy import create_engine

        from vectorx.catalog.service import CatalogService
        from vectorx.storage.postgres.catalog_repository import PostgresCatalogRepository
    except ImportError as exc:
        print(
            "PostgreSQL support is not installed. Install it with: "
            "pip install -e '.[postgres]'",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    content = path.read_text(encoding="utf-8")
    engine = create_engine(db_url)
    try:
        service = CatalogService(PostgresCatalogRepository(engine))
        snapshot = service.import_snapshot(
            "SRC-003",
            content,
            owner_id=None,
            description="Синтетический демо-каталог пилота сбережений",
        )
        terms = [
            point.value
            for point in service.list_deposit_terms(owner_scope=None)
            if point.value is not None and point.value.snapshot_id == snapshot.id
        ]
        publications = [
            service.publish_deposit_terms(
                term.id, operator_id=None, allow_demo=True
            )
            for term in terms
        ]
    finally:
        engine.dispose()

    print(f"snapshot_id: {snapshot.id}")
    print(f"published_terms: {len(publications)}")
    print("demo: true")
    return 0


def _identity_bootstrap_admin_command(email: str, password_stdin: bool) -> int:
    password = _read_stdin_password() if password_stdin else _prompt_password(confirm=True)
    runner = _identity_command_runner()
    user = runner(lambda service: service.bootstrap_admin(email, password))
    print(f"user_id: {user.id}")
    print(f"email: {user.email}")
    print(f"role: {user.role.value}")
    return 0


def _identity_grant_access_command(
    email: str, role: str, password_stdin: bool, operator_email: str | None
) -> int:
    password = _read_stdin_password() if password_stdin else _prompt_password(confirm=True)
    operator, operator_password = _operator_credentials(operator_email)
    runner = _identity_command_runner()
    user = runner(
        lambda service: service.grant_access(
            operator,
            operator_password,
            email,
            password,
            role=Role.ADMIN if role == "admin" else Role.USER,
        )
    )
    print(f"user_id: {user.id}")
    print(f"email: {user.email}")
    print(f"role: {user.role.value}")
    return 0


def _identity_reset_password_command(
    email: str, password_stdin: bool, operator_email: str | None
) -> int:
    password = _read_stdin_password() if password_stdin else _prompt_password(confirm=True)
    operator, operator_password = _operator_credentials(operator_email)
    runner = _identity_command_runner()
    user = runner(
        lambda service: service.operator_reset_password(
            operator, operator_password, email, password
        )
    )
    print(f"user_id: {user.id}")
    print(f"email: {user.email}")
    print("sessions_revoked: all")
    return 0


def _identity_revoke_sessions_command(
    email: str, operator_email: str | None
) -> int:
    operator, operator_password = _operator_credentials(operator_email)
    runner = _identity_command_runner()
    revoked = runner(
        lambda service: service.operator_revoke_sessions(
            operator, operator_password, email
        )
    )
    print(f"email: {email}")
    print(f"active_sessions_revoked: {revoked}")
    return 0


def _identity_set_active_command(
    email: str, active: str, operator_email: str | None
) -> int:
    operator, operator_password = _operator_credentials(operator_email)
    runner = _identity_command_runner()
    user = runner(
        lambda service: service.operator_set_active(
            operator,
            operator_password,
            email,
            active == "true",
        )
    )
    print(f"user_id: {user.id}")
    print(f"email: {user.email}")
    print(f"active: {'true' if user.is_active else 'false'}")
    return 0


def _identity_list_sessions_command(
    email: str, operator_email: str | None
) -> int:
    operator, operator_password = _operator_credentials(operator_email)
    runner = _identity_command_runner()
    sessions = runner(
        lambda service: service.operator_list_sessions(
            operator, operator_password, email
        )
    )
    print(f"email: {email}")
    print(f"session_count: {len(sessions)}")
    for session in sessions:
        print(f"session_id: {session.id}")
        print(f"created_at: {session.created_at.isoformat()}")
        print(f"expires_at: {session.expires_at.isoformat()}")
        print(f"revoked_at: {session.revoked_at.isoformat() if session.revoked_at else 'null'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "run":
        return _run_command(args.config)
    if args.command == "jobs" and args.jobs_command == "run-due":
        return _jobs_run_due_command(args.limit)
    if args.command == "savings-pilot" and args.savings_command == "seed-demo":
        return _seed_savings_demo_command(args.file)
    if args.command == "identity":
        try:
            if args.identity_command == "bootstrap-admin":
                return _identity_bootstrap_admin_command(
                    args.email, args.password_stdin
                )
            if args.identity_command == "grant-access":
                return _identity_grant_access_command(
                    args.email,
                    args.role,
                    args.password_stdin,
                    args.operator_email,
                )
            if args.identity_command == "reset-password":
                return _identity_reset_password_command(
                    args.email, args.password_stdin, args.operator_email
                )
            if args.identity_command == "revoke-sessions":
                return _identity_revoke_sessions_command(
                    args.email, args.operator_email
                )
            if args.identity_command == "set-active":
                return _identity_set_active_command(
                    args.email, args.active, args.operator_email
                )
            if args.identity_command == "list-sessions":
                return _identity_list_sessions_command(
                    args.email, args.operator_email
                )
        except IdentityError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    raise SystemExit(f"unknown command: {args.command}")
