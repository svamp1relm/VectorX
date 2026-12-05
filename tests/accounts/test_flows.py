"""Cash-flow, transfer and valuation-history tests (stage 4, step 4).

A flow linked to an active transfer is internal — never income/expense of
the capital. Linking is always explicit: ambiguous pairs (same account,
wrong direction, mismatched amount/currency) are rejected, never guessed.
The recorded-value history never lets a future version leak into the past.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from vectorx.accounts.errors import (
    ACCOUNT_ARCHIVED,
    CONFIRMATION_REQUIRED,
    CONTRADICTORY_VALUES,
    FLOW_ALREADY_LINKED,
    INVALID_AMOUNT,
    INVALID_CURRENCY,
    AccountsError,
    AccountsNotFoundError,
)
from vectorx.accounts.models import FlowKind, TransferStatus
from vectorx.accounts.service import AccountsService
from vectorx.accounts.valuation import ValuationStatus
from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)
YESTERDAY = datetime(2026, 1, 19, 12, 0, tzinfo=UTC)


@pytest.fixture
def service(clean_postgres_engine) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW)


@pytest.fixture
def accounts(service: AccountsService):
    first = service.create_account(
        owner_id=None, organization="Банк", kind="brokerage", name="ИИС", currency="RUB"
    )
    second = service.create_account(
        owner_id=None, organization="Банк", kind="cash", name="Карта", currency="RUB"
    )
    return first, second


def _flow(service, account_id, kind, amount="1000", currency="RUB"):
    return service.add_flow(
        account_id=account_id,
        owner_scope=None,
        kind=kind,
        amount=amount,
        currency=currency,
        occurred_on=date(2026, 1, 18),
    )


def test_add_and_list_flows(service, accounts):
    first, _ = accounts
    deposit = _flow(service, first.id, "deposit", amount="5000.50")
    withdrawal = _flow(service, first.id, "withdrawal", amount="100")
    flows = service.list_flows(first.id, owner_scope=None)
    assert [f.id for f in flows] == [deposit.id, withdrawal.id]
    assert flows[0].kind == FlowKind.DEPOSIT
    assert flows[0].amount == Decimal("5000.50")
    assert flows[0].transfer_id is None
    assert flows[0].source_code == "SRC-010"


def test_flow_validation(service, accounts):
    first, _ = accounts
    with pytest.raises(AccountsError) as excinfo:
        _flow(service, first.id, "deposit", amount="0")
    assert excinfo.value.reason == INVALID_AMOUNT
    with pytest.raises(AccountsError) as excinfo:
        _flow(service, first.id, "deposit", currency="RU")
    assert excinfo.value.reason == INVALID_CURRENCY


def test_flows_forbidden_on_archived_account(service, accounts):
    first, _ = accounts
    service.archive_account(first.id, owner_scope=None, confirmed=True)
    with pytest.raises(AccountsError) as excinfo:
        _flow(service, first.id, "deposit")
    assert excinfo.value.reason == ACCOUNT_ARCHIVED


def test_link_transfer_marks_both_flows_internal(service, accounts):
    first, second = accounts
    outflow = _flow(service, first.id, "withdrawal")
    inflow = _flow(service, second.id, "deposit")
    transfer = service.link_transfer(
        owner_id=None, owner_scope=None, outflow_id=outflow.id, inflow_id=inflow.id
    )
    assert transfer.status == TransferStatus.ACTIVE
    flows = {f.id: f for f in service.list_flows(first.id, owner_scope=None)}
    flows.update({f.id: f for f in service.list_flows(second.id, owner_scope=None)})
    assert flows[outflow.id].transfer_id == transfer.id
    assert flows[inflow.id].transfer_id == transfer.id
    listed = service.list_transfers(owner_scope=None)
    assert [t.id for t in listed] == [transfer.id]


def test_link_transfer_rejects_ambiguous_pairs(service, accounts):
    first, second = accounts
    outflow = _flow(service, first.id, "withdrawal")
    deposit_same_account = _flow(service, first.id, "deposit")
    with pytest.raises(AccountsError) as excinfo:
        service.link_transfer(
            owner_id=None, owner_scope=None,
            outflow_id=outflow.id, inflow_id=deposit_same_account.id,
        )
    assert excinfo.value.reason == CONTRADICTORY_VALUES

    other_outflow = _flow(service, second.id, "withdrawal")
    with pytest.raises(AccountsError) as excinfo:
        service.link_transfer(
            owner_id=None, owner_scope=None,
            outflow_id=outflow.id, inflow_id=other_outflow.id,
        )
    assert excinfo.value.reason == CONTRADICTORY_VALUES

    mismatched_amount = _flow(service, second.id, "deposit", amount="999")
    with pytest.raises(AccountsError) as excinfo:
        service.link_transfer(
            owner_id=None, owner_scope=None,
            outflow_id=outflow.id, inflow_id=mismatched_amount.id,
        )
    assert excinfo.value.reason == CONTRADICTORY_VALUES

    mismatched_currency = _flow(service, second.id, "deposit", currency="USD")
    with pytest.raises(AccountsError) as excinfo:
        service.link_transfer(
            owner_id=None, owner_scope=None,
            outflow_id=outflow.id, inflow_id=mismatched_currency.id,
        )
    assert excinfo.value.reason == CONTRADICTORY_VALUES


def test_link_transfer_rejects_already_linked_and_unknown(service, accounts):
    first, second = accounts
    outflow = _flow(service, first.id, "withdrawal")
    inflow = _flow(service, second.id, "deposit")
    service.link_transfer(
        owner_id=None, owner_scope=None, outflow_id=outflow.id, inflow_id=inflow.id
    )
    with pytest.raises(AccountsError) as excinfo:
        service.link_transfer(
            owner_id=None, owner_scope=None, outflow_id=outflow.id, inflow_id=inflow.id
        )
    assert excinfo.value.reason == FLOW_ALREADY_LINKED
    with pytest.raises(AccountsNotFoundError):
        service.link_transfer(
            owner_id=None, owner_scope=None, outflow_id=outflow.id, inflow_id=99999
        )


def test_cancel_transfer_requires_confirmation_and_keeps_record(service, accounts):
    first, second = accounts
    outflow = _flow(service, first.id, "withdrawal")
    inflow = _flow(service, second.id, "deposit")
    transfer = service.link_transfer(
        owner_id=None, owner_scope=None, outflow_id=outflow.id, inflow_id=inflow.id
    )
    with pytest.raises(AccountsError) as excinfo:
        service.cancel_transfer(transfer.id, owner_scope=None, confirmed=False)
    assert excinfo.value.reason == CONFIRMATION_REQUIRED
    cancelled = service.cancel_transfer(transfer.id, owner_scope=None, confirmed=True)
    assert cancelled.status == TransferStatus.CANCELLED
    assert cancelled.cancelled_at == NOW
    again = service.cancel_transfer(transfer.id, owner_scope=None, confirmed=False)
    assert again.status == TransferStatus.CANCELLED


def test_owner_isolation(service, clean_postgres_engine):
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    user_a = identity.register("flow-a@example.com", "password123")
    user_b = identity.register("flow-b@example.com", "password123")
    own = service.create_account(
        owner_id=user_a.id, organization="Банк", kind="cash", name="Мой", currency="RUB"
    )
    foreign_flow = service.add_flow(
        account_id=own.id, owner_scope=user_a.id, kind="deposit",
        amount="100", currency="RUB", occurred_on=date(2026, 1, 18),
    )
    with pytest.raises(AccountsNotFoundError):
        service.list_flows(own.id, owner_scope=user_b.id)
    with pytest.raises(AccountsNotFoundError):
        service.link_transfer(
            owner_id=user_b.id, owner_scope=user_b.id,
            outflow_id=foreign_flow.id, inflow_id=foreign_flow.id,
        )


def test_valuation_history_uses_versions_recorded_before_date(clean_postgres_engine):
    yesterday = AccountsService(
        PostgresAccountsRepository(clean_postgres_engine), now=lambda: YESTERDAY
    )
    service = AccountsService(
        PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW
    )
    account = yesterday.create_account(
        owner_id=None, organization="Банк", kind="brokerage", name="ИИС", currency="RUB"
    )
    view = yesterday.add_position(
        account_id=account.id, owner_scope=None, asset_kind="security",
        asset_ref="RU000A0", unit="piece", quantity="10",
        price="100", price_currency="RUB", price_as_of=date(2026, 1, 15),
    )
    service.correct_position(
        position_id=view.position.id, owner_scope=None, quantity="10",
        price="130", price_currency="RUB", price_as_of=date(2026, 1, 20),
    )
    history = service.valuation_history(
        account.id,
        owner_scope=None,
        dates=[date(2026, 1, 20), date(2026, 1, 19), date(2026, 1, 19)],
    )
    assert [item.as_of for item in history] == [date(2026, 1, 19), date(2026, 1, 20)]
    assert history[0].total == Decimal(1000)
    assert history[1].total == Decimal(1300)
    assert all(item.complete for item in history)


def test_valuation_history_respects_fx_rate_as_of(clean_postgres_engine):
    yesterday = AccountsService(
        PostgresAccountsRepository(clean_postgres_engine), now=lambda: YESTERDAY
    )
    service = AccountsService(
        PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW
    )
    account = yesterday.create_account(
        owner_id=None, organization="Банк", kind="cash", name="Валютный", currency="USD"
    )
    yesterday.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="USD", unit="currency", quantity="100",
        price="1", price_currency="USD", price_as_of=date(2026, 1, 15),
    )
    service.add_fx_rate(
        owner_id=None, base_currency="USD", quote_currency="RUB",
        rate="90", as_of=date(2026, 1, 20),
    )
    history = service.valuation_history(
        account.id, owner_scope=None, dates=[date(2026, 1, 19), date(2026, 1, 20)]
    )
    assert history[0].positions[0].status == ValuationStatus.FX_UNKNOWN
    assert history[0].total is None
    assert not history[0].complete
    assert history[1].total == Decimal(9000)
    assert history[1].complete
