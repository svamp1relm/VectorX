"""Service tests of the target-balance contour (stage 5, step 1, S3.1):

draft/activation semantics, validation issues (share sum, tolerance,
unknown class, unclassified position, empty scope), scope and classification
rules, versioning (new edition never rewrites history) and owner isolation.
"""

from datetime import date
from decimal import Decimal

import pytest

from vectorx.accounts.service import AccountsService
from vectorx.balance.errors import (
    ACTIVATION_INVALID,
    CLASS_UNKNOWN,
    CONFIG_ARCHIVED,
    CONFIRMATION_REQUIRED,
    DUPLICATE_VALUE,
    FIELD_REQUIRED,
    POSITION_UNCLASSIFIED,
    SCOPE_EMPTY,
    SHARE_SUM_INVALID,
    TOLERANCE_NEGATIVE,
    ActivationValidationError,
    BalanceError,
    BalanceNotFoundError,
)
from vectorx.balance.models import ConfigStatus, VersionStatus
from vectorx.balance.repository import ClassTargetInput
from vectorx.balance.service import BalanceService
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


def _account(accounts, name="Текущий", currency="RUB"):
    return accounts.create_account(
        owner_id=None, organization="Банк", kind="cash", name=name, currency=currency
    )


def _position(accounts, account_id, asset_ref="RUB", asset_kind="currency", price="1"):
    return accounts.add_position(
        account_id=account_id,
        owner_scope=None,
        asset_kind=asset_kind,
        asset_ref=asset_ref,
        unit="currency",
        quantity="100",
        price=price,
        price_currency="RUB" if price else None,
        price_as_of=date(2026, 1, 1) if price else None,
    )


def _targets(*items):
    return [
        ClassTargetInput(
            class_name=name,
            target_share=Decimal(share),
            tolerance_pp=Decimal(tolerance),
        )
        for name, share, tolerance in items
    ]


def _ready_config(balance, accounts):
    """A config fully prepared for activation: two classes, one account with
    two classified positions."""
    config = balance.create_config(owner_id=None, name="Основной баланс")
    account = _account(accounts)
    cash = _position(accounts, account.id, asset_ref="RUB")
    metal = _position(
        accounts, account.id, asset_ref="XAU", asset_kind="metal", price="5000"
    )
    balance.set_scope(config.id, owner_scope=None, account_ids=[account.id])
    balance.set_classification(
        config_id=config.id,
        owner_scope=None,
        mappings=[(cash.position.id, "protective"), (metal.position.id, "growth")],
    )
    version = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=_targets(("protective", "0.7", "5"), ("growth", "0.3", "5")),
    )
    return config, account, version


def test_create_config_and_get_detail(balance):
    config = balance.create_config(owner_id=None, name="Первый", note="заметка")
    assert config.status == ConfigStatus.OPEN

    detail = balance.get_detail(config.id, owner_scope=None)
    assert detail.config.name == "Первый"
    assert detail.versions == ()
    assert detail.account_ids == ()
    assert detail.classifications == ()


def test_create_config_requires_name(balance):
    with pytest.raises(BalanceError) as excinfo:
        balance.create_config(owner_id=None, name="  ")
    assert excinfo.value.reason == FIELD_REQUIRED


def test_version_appends_and_never_rewrites(balance, accounts):
    config, _, first = _ready_config(balance, accounts)
    second = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=_targets(("protective", "0.6", "4"), ("growth", "0.4", "4")),
    )
    assert second.version == 2
    assert second.supersedes_id == first.id

    history = balance.list_versions(config.id, owner_scope=None)
    assert [v.version for v in history] == [2, 1]
    assert history[1].targets[0].target_share == Decimal("0.7")


def test_duplicate_class_names_rejected(balance, accounts):
    config, _, _ = _ready_config(balance, accounts)
    with pytest.raises(BalanceError) as excinfo:
        balance.create_version(
            config_id=config.id,
            owner_scope=None,
            targets=_targets(("protective", "0.7", "5"), ("protective", "0.3", "5")),
        )
    assert excinfo.value.reason == "CLASS_DUPLICATE"


def test_activation_requires_confirmation(balance, accounts):
    config, _, version = _ready_config(balance, accounts)
    with pytest.raises(BalanceError) as excinfo:
        balance.activate(config.id, version.id, owner_scope=None, confirmed=False)
    assert excinfo.value.reason == CONFIRMATION_REQUIRED


def test_activation_succeeds_and_supersedes(balance, accounts):
    config, _, first = _ready_config(balance, accounts)
    active = balance.activate(config.id, first.id, owner_scope=None, confirmed=True)
    assert active.status == VersionStatus.ACTIVE
    assert active.activated_at is not None

    # A new edition activates and supersedes the previous one atomically.
    second = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=_targets(("protective", "0.6", "5"), ("growth", "0.4", "5")),
    )
    balance.activate(config.id, second.id, owner_scope=None, confirmed=True)
    history = {v.version: v for v in balance.list_versions(config.id, owner_scope=None)}
    assert history[1].status == VersionStatus.SUPERSEDED
    assert history[2].status == VersionStatus.ACTIVE

    # Reactivating the active version is a no-op; the superseded one is blocked.
    assert balance.activate(config.id, second.id, owner_scope=None, confirmed=True).id == second.id
    with pytest.raises(ActivationValidationError) as excinfo:
        balance.activate(config.id, first.id, owner_scope=None, confirmed=True)
    assert excinfo.value.reason == ACTIVATION_INVALID
    assert any(i["code"] == "VERSION_SUPERSEDED" for i in excinfo.value.issues)


def test_validation_issues_cover_all_rules(balance, accounts):
    config = balance.create_config(owner_id=None, name="Баланс")
    account = _account(accounts)
    position = _position(accounts, account.id)
    version = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=_targets(("protective", "0.9", "-1"), ("growth", "0.2", "5")),
    )
    # Unclassified position in the covered account + empty scope + bad shares.
    issues = balance.validate(config.id, version.id, owner_scope=None)
    codes = {issue["code"] for issue in issues}
    assert SHARE_SUM_INVALID in codes
    assert TOLERANCE_NEGATIVE in codes
    assert SCOPE_EMPTY in codes

    balance.set_scope(config.id, owner_scope=None, account_ids=[account.id])
    issues = balance.validate(config.id, version.id, owner_scope=None)
    codes = {issue["code"] for issue in issues}
    assert POSITION_UNCLASSIFIED in codes

    balance.set_classification(
        config_id=config.id, owner_scope=None, mappings=[(position.position.id, "unknown-class")]
    )
    issues = balance.validate(config.id, version.id, owner_scope=None)
    assert CLASS_UNKNOWN in {issue["code"] for issue in issues}

    balance.set_classification(
        config_id=config.id, owner_scope=None, mappings=[(position.position.id, "protective")]
    )
    issues = balance.validate(config.id, version.id, owner_scope=None)
    assert {issue["code"] for issue in issues} == {SHARE_SUM_INVALID, TOLERANCE_NEGATIVE}

    with pytest.raises(ActivationValidationError):
        balance.activate(config.id, version.id, owner_scope=None, confirmed=True)


def test_draft_and_unsupported_positions_are_not_required(balance, accounts):
    config = balance.create_config(owner_id=None, name="Баланс")
    account = _account(accounts)
    confirmed = _position(accounts, account.id)
    draft = accounts.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="currency",
        asset_ref="EUR",
        unit="currency",
        quantity="10",
        status="draft",
    )
    unsupported = accounts.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="unsupported",
        asset_ref="ART-001",
        unit="piece",
        quantity="1",
    )
    balance.set_scope(config.id, owner_scope=None, account_ids=[account.id])
    version = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=_targets(("protective", "1", "5")),
    )
    balance.set_classification(
        config_id=config.id, owner_scope=None, mappings=[(confirmed.position.id, "protective")]
    )
    issues = balance.validate(config.id, version.id, owner_scope=None)
    assert issues == ()
    assert draft.position.id != unsupported.position.id


def test_scope_rejects_duplicates_and_unknown_accounts(balance, accounts):
    config = balance.create_config(owner_id=None, name="Баланс")
    account = _account(accounts)
    with pytest.raises(BalanceError) as excinfo:
        balance.set_scope(
            config.id, owner_scope=None, account_ids=[account.id, account.id]
        )
    assert excinfo.value.reason == DUPLICATE_VALUE
    with pytest.raises(BalanceNotFoundError):
        balance.set_scope(config.id, owner_scope=None, account_ids=[999999])


def test_classification_requires_owned_position(balance, accounts):
    config = balance.create_config(owner_id=None, name="Баланс")
    with pytest.raises(BalanceNotFoundError):
        balance.set_classification(
            config_id=config.id, owner_scope=None, mappings=[(424242, "protective")]
        )


def test_classification_removal(balance, accounts):
    config = balance.create_config(owner_id=None, name="Баланс")
    account = _account(accounts)
    position = _position(accounts, account.id)
    balance.set_classification(
        config_id=config.id, owner_scope=None, mappings=[(position.position.id, "protective")]
    )
    balance.set_classification(
        config_id=config.id, owner_scope=None, mappings=[(position.position.id, None)]
    )
    detail = balance.get_detail(config.id, owner_scope=None)
    assert detail.classifications == ()


def test_archive_requires_confirmation_and_blocks_changes(balance, accounts):
    config, _, _ = _ready_config(balance, accounts)
    with pytest.raises(BalanceError) as excinfo:
        balance.archive_config(config.id, owner_scope=None, confirmed=False)
    assert excinfo.value.reason == CONFIRMATION_REQUIRED

    archived = balance.archive_config(config.id, owner_scope=None, confirmed=True)
    assert archived.status == ConfigStatus.ARCHIVED
    with pytest.raises(BalanceError) as excinfo:
        balance.create_version(
            config_id=config.id,
            owner_scope=None,
            targets=_targets(("protective", "1", "5")),
        )
    assert excinfo.value.reason == CONFIG_ARCHIVED


def test_owner_isolation(clean_postgres_engine, balance, accounts):
    from vectorx.identity.service import IdentityService
    from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    user_a = identity.register("balance-a@example.com", "password123")
    user_b = identity.register("balance-b@example.com", "password123")

    config = balance.create_config(owner_id=user_a.id, name="Баланс A")
    assert balance.get_config(config.id, owner_scope=None).id == config.id
    with pytest.raises(BalanceNotFoundError):
        balance.get_config(config.id, owner_scope=user_b.id)
    assert balance.list_configs(owner_scope=user_b.id) == ()
