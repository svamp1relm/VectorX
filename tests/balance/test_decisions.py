"""Signal decisions and in-app notifications (stage 5, step 5, S3.2/REG-10):

final decisions are a no-op on repeat, `later` postpones, dismissal needs a
comment, notifications dedup by signal, unsubscribing stops new messages
without deleting history, and a notification failure never cancels a signal.
"""

from datetime import date

import pytest

from tests.balance.test_deviation import _active_config
from tests.balance.test_signals import _breach
from vectorx.accounts.service import AccountsService
from vectorx.balance.errors import (
    COMMENT_REQUIRED,
    DECISION_INVALID,
    UNKNOWN_NOTIFICATION_KIND,
    BalanceError,
    BalanceNotFoundError,
)
from vectorx.balance.service import BalanceService
from vectorx.balance.signals import NOTIFICATION_SIGNAL_CREATED, DecisionKind
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.balance_repository import PostgresBalanceRepository


@pytest.fixture
def accounts_repo(clean_postgres_engine):
    return PostgresAccountsRepository(clean_postgres_engine)


@pytest.fixture
def accounts(accounts_repo):
    return AccountsService(accounts_repo)


@pytest.fixture
def balance(clean_postgres_engine, accounts_repo):
    return BalanceService(PostgresBalanceRepository(clean_postgres_engine), accounts_repo)


@pytest.fixture
def signal(balance, accounts):
    config = _active_config(balance, accounts)
    _breach(balance, accounts, config)
    created = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    return config, created[0]


def test_decision_roundtrip_and_repeat_is_noop(balance, signal):
    config, created = signal
    decision = balance.decide_signal(
        created.id, owner_scope=None, owner_id=None, decision="confirmed"
    )
    assert decision.decision == DecisionKind.CONFIRMED

    repeated = balance.decide_signal(
        created.id, owner_scope=None, owner_id=None, decision="dismissed", comment="позже"
    )
    assert repeated.id == decision.id
    assert repeated.decision == DecisionKind.CONFIRMED

    history = balance.list_decisions(config.id, owner_scope=None)
    assert [item.id for item in history] == [decision.id]


def test_dismissal_requires_a_comment(balance, signal):
    _, created = signal
    with pytest.raises(BalanceError) as excinfo:
        balance.decide_signal(
            created.id, owner_scope=None, owner_id=None, decision="dismissed"
        )
    assert excinfo.value.reason == COMMENT_REQUIRED


def test_later_postpones_and_allows_a_final_decision(balance, signal):
    _, created = signal
    later = balance.decide_signal(
        created.id, owner_scope=None, owner_id=None, decision="later"
    )
    assert later.decision == DecisionKind.LATER
    final = balance.decide_signal(
        created.id, owner_scope=None, owner_id=None, decision="dismissed", comment="не актуально"
    )
    assert final.decision == DecisionKind.DISMISSED
    assert final.id != later.id
    noop = balance.decide_signal(
        created.id, owner_scope=None, owner_id=None, decision="confirmed"
    )
    assert noop.id == final.id


def test_unknown_decision_rejected(balance, signal):
    _, created = signal
    with pytest.raises(BalanceError) as excinfo:
        balance.decide_signal(
            created.id, owner_scope=None, owner_id=None, decision="approve"
        )
    assert excinfo.value.reason == DECISION_INVALID


def test_unknown_signal_is_404(balance):
    with pytest.raises(BalanceNotFoundError):
        balance.decide_signal(999999, owner_scope=None, owner_id=None, decision="confirmed")


def test_signal_creation_delivers_deduped_in_app_notification(balance, signal):
    _, created = signal
    notifications = balance.list_notifications(owner_scope=None)
    assert len(notifications) == 2  # one per breached class of the fixture
    assert {n.kind for n in notifications} == {NOTIFICATION_SIGNAL_CREATED}
    mine = next(n for n in notifications if n.signal_id == created.id)
    assert mine.payload["no_trade"] is True
    assert mine.read_at is None

    # re-evaluation is a no-op and never duplicates the message
    balance.evaluate_signals(
        created.config_id, owner_scope=None, on_date=date(2026, 1, 10)
    )
    assert len(balance.list_notifications(owner_scope=None)) == 2

    read = balance.mark_notification_read(mine.id, owner_scope=None)
    assert read.read_at is not None


def test_unsubscribe_stops_new_notifications_without_deleting_history(balance, accounts):
    config = _active_config(balance, accounts)
    prefs = balance.set_notification_prefs(owner_id=None, enabled_kinds=[])
    assert prefs.enabled_kinds == ()
    _breach(balance, accounts, config)
    created = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert len(created) == 2
    assert balance.list_notifications(owner_scope=None) == ()

    balance.set_notification_prefs(owner_id=None, enabled_kinds=[NOTIFICATION_SIGNAL_CREATED])
    # new breach day delivers again; history is append-only
    created2 = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 11))
    assert len(created2) == 2
    assert len(balance.list_notifications(owner_scope=None)) == 2


def test_unknown_notification_kind_rejected(balance):
    with pytest.raises(BalanceError) as excinfo:
        balance.set_notification_prefs(owner_id=None, enabled_kinds=["email"])
    assert excinfo.value.reason == UNKNOWN_NOTIFICATION_KIND


def test_notification_failure_does_not_cancel_the_signal(
    clean_postgres_engine, accounts, accounts_repo, monkeypatch
):
    repository = PostgresBalanceRepository(clean_postgres_engine)
    service = BalanceService(repository, accounts_repo)
    config = _active_config(service, accounts)
    _breach(service, accounts, config)

    def failing_insert(**kwargs):
        raise RuntimeError("delivery failed")

    monkeypatch.setattr(repository, "insert_notification", failing_insert)
    created = service.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert len(created) == 2
    assert service.list_notifications(owner_scope=None) == ()
