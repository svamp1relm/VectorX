"""Import-session tests (stage 4, step 2, S2.2): preview-first flow,
per-row validation, duplicate reporting, confirm modes, idempotency and the
final report."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vectorx.accounts.errors import (
    ACCOUNT_ARCHIVED,
    IMPORT_HAS_ERRORS,
    AccountsError,
    AccountsNotFoundError,
)
from vectorx.accounts.models import ImportRowStatus, ImportStatus
from vectorx.accounts.service import AccountsService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)

CSV_OK = """asset_kind,asset_ref,unit,quantity,price,price_currency,price_as_of,note
currency,RUB,currency,100000,,,,
metal,XAU,gram,12.5,8500.123,rub,2026-01-15,из выписки
"""

CSV_MIXED = """asset_kind,asset_ref,unit,quantity,price,price_currency,price_as_of,note
currency,RUB,currency,100000,,,,
currency,USD,currency,not-a-number,,,,
security,RU000A0,piece,10,99.5,,2026-01-15,
"""


@pytest.fixture
def service(clean_postgres_engine) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW)


@pytest.fixture
def account(service: AccountsService):
    return service.create_account(
        owner_id=None, organization="Банк", kind="brokerage", name="ИИС", currency="RUB"
    )


def test_preview_validates_rows_without_applying(service, account):
    preview = service.create_import(
        owner_id=None,
        account_id=account.id,
        owner_scope=None,
        filename="stmt.csv",
        content=CSV_OK,
    )
    assert preview.session.status == ImportStatus.PREVIEW
    assert [row.status for row in preview.rows] == [
        ImportRowStatus.VALID,
        ImportRowStatus.VALID,
    ]
    # nothing applied before confirm
    assert service.list_positions(account.id, owner_scope=None) == ()


def test_confirm_all_applies_rows_and_reports(service, account):
    preview = service.create_import(
        owner_id=None, account_id=account.id, owner_scope=None,
        filename="stmt.csv", content=CSV_OK,
    )
    confirmed = service.confirm_import(preview.session.id, owner_scope=None, mode="all")
    assert confirmed.session.status == ImportStatus.CONFIRMED
    assert confirmed.session.report == {
        "total_rows": 2,
        "added": 2,
        "duplicates_skipped": 0,
        "errors_skipped": 0,
    }
    assert all(row.status == ImportRowStatus.IMPORTED for row in confirmed.rows)

    positions = service.list_positions(account.id, owner_scope=None)
    assert len(positions) == 2
    metal = next(p for p in positions if p.position.asset_ref == "XAU")
    assert metal.current.price == Decimal("8500.123")
    assert metal.current.price_currency == "RUB"
    assert metal.current.import_id == preview.session.id


def test_reimport_is_idempotent(service, account):
    first = service.create_import(
        owner_id=None, account_id=account.id, owner_scope=None,
        filename="stmt.csv", content=CSV_OK,
    )
    service.confirm_import(first.session.id, owner_scope=None, mode="all")
    second = service.create_import(
        owner_id=None, account_id=account.id, owner_scope=None,
        filename="stmt-copy.csv", content=CSV_OK,
    )
    assert second.session.id == first.session.id
    assert second.session.status == ImportStatus.CONFIRMED
    assert len(service.list_positions(account.id, owner_scope=None)) == 2

    # re-confirming returns the stored report without side effects
    again = service.confirm_import(first.session.id, owner_scope=None, mode="all")
    assert again.session.report["added"] == 2
    assert len(service.list_positions(account.id, owner_scope=None)) == 2


def test_errors_block_full_import_but_valid_subset_is_allowed(service, account):
    preview = service.create_import(
        owner_id=None, account_id=account.id, owner_scope=None,
        filename="mixed.csv", content=CSV_MIXED,
    )
    statuses = [row.status for row in preview.rows]
    assert statuses == [
        ImportRowStatus.VALID,
        ImportRowStatus.ERROR,
        ImportRowStatus.ERROR,  # price without price_currency
    ]

    with pytest.raises(AccountsError) as excinfo:
        service.confirm_import(preview.session.id, owner_scope=None, mode="all")
    assert excinfo.value.reason == IMPORT_HAS_ERRORS

    confirmed = service.confirm_import(preview.session.id, owner_scope=None, mode="valid_only")
    assert confirmed.session.report["added"] == 1
    assert confirmed.session.report["errors_skipped"] == 2
    assert len(service.list_positions(account.id, owner_scope=None)) == 1


def test_duplicates_are_reported_and_never_merged(service, account):
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="RUB", unit="currency", quantity="500",
    )
    content = (
        "asset_kind,asset_ref,unit,quantity\n"
        "currency,RUB,currency,100000\n"      # duplicate of the existing position
        "currency,USD,currency,10\n"
        "currency,USD,currency,20\n"          # duplicate inside the file
    )
    preview = service.create_import(
        owner_id=None, account_id=account.id, owner_scope=None,
        filename="dup.csv", content=content,
    )
    assert [row.status for row in preview.rows] == [
        ImportRowStatus.DUPLICATE,
        ImportRowStatus.VALID,
        ImportRowStatus.DUPLICATE,
    ]
    confirmed = service.confirm_import(preview.session.id, owner_scope=None, mode="all")
    assert confirmed.session.report["added"] == 1
    assert confirmed.session.report["duplicates_skipped"] == 2
    positions = service.list_positions(account.id, owner_scope=None)
    rub = next(p for p in positions if p.position.asset_ref == "RUB")
    assert rub.current.quantity == Decimal(500)  # unchanged


def test_column_mapping_and_semicolon_delimiter(service, account):
    content = "Тип;Актив;Ед.;Кол-во\ncurrency;EUR;currency;250.5\n"
    preview = service.create_import(
        owner_id=None, account_id=account.id, owner_scope=None,
        filename="bank.csv", content=content,
        mapping={"asset_kind": "Тип", "asset_ref": "Актив", "unit": "Ед.", "quantity": "Кол-во"},
    )
    assert [row.status for row in preview.rows] == [ImportRowStatus.VALID]
    confirmed = service.confirm_import(preview.session.id, owner_scope=None, mode="all")
    assert confirmed.session.report["added"] == 1
    position = service.list_positions(account.id, owner_scope=None)[0]
    assert position.current.quantity == Decimal("250.5")


def test_import_requires_existing_visible_account(service):
    with pytest.raises(AccountsNotFoundError):
        service.create_import(
            owner_id=None, account_id=9999, owner_scope=None,
            filename="x.csv", content=CSV_OK,
        )


def test_import_into_archived_account_rejected(service, account):
    service.archive_account(account.id, owner_scope=None, confirmed=True)
    with pytest.raises(AccountsError) as excinfo:
        service.create_import(
            owner_id=None, account_id=account.id, owner_scope=None,
            filename="x.csv", content=CSV_OK,
        )
    assert excinfo.value.reason == ACCOUNT_ARCHIVED
