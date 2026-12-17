"""Storage protocol of the capital-accounts contour (stage 4).

The domain depends on this protocol only; the PostgreSQL implementation
lives in `vectorx.storage.postgres.account_repository` (library-first).
Scoped reads follow the stage-1 convention: `owner_scope=None` is unscoped
(CLI / auth-disabled mode or admin), otherwise only rows of exactly that
owner are visible.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

from vectorx.accounts.models import (
    Account,
    CashFlow,
    Connection,
    ImportRow,
    ImportSession,
    Position,
    PositionVersion,
    Reconciliation,
    SavingsDepositCorrectionInput,
    SavingsDepositCreateInput,
    SavingsDepositExtensionResult,
    SavingsDepositVersion,
    SavingsDepositView,
    SavingsDepositWriteResult,
    Transfer,
)
from vectorx.accounts.valuation import FxRateRecord


@dataclass(frozen=True, slots=True)
class ImportRowInput:
    row_no: int
    status: str
    reason: str
    payload: dict


class AccountsRepository(Protocol):
    def insert_account(
        self,
        *,
        owner_id: int | None,
        organization: str,
        kind: str,
        name: str,
        currency: str,
        note: str,
        now: datetime,
    ) -> Account: ...

    def find_account_by_identity(
        self,
        *,
        owner_id: int | None,
        organization: str,
        kind: str,
        name: str,
        currency: str,
    ) -> Account | None: ...

    def get_account(self, account_id: int, *, owner_scope: int | None) -> Account | None: ...

    def list_accounts(
        self, *, owner_scope: int | None, include_archived: bool
    ) -> tuple[Account, ...]: ...

    def archive_account(self, account_id: int, *, now: datetime) -> Account | None: ...

    def insert_position(
        self, *, account_id: int, asset_kind: str, asset_ref: str, unit: str, now: datetime
    ) -> Position: ...

    def get_position(self, position_id: int) -> Position | None: ...

    def get_position_by_identity(
        self, *, account_id: int, asset_kind: str, asset_ref: str, unit: str
    ) -> Position | None: ...

    def list_positions(self, account_id: int) -> tuple[Position, ...]: ...

    def insert_position_version(
        self,
        *,
        position_id: int,
        version: int,
        supersedes_id: int | None,
        quantity: Decimal,
        price: Decimal | None,
        price_currency: str | None,
        price_as_of: date | None,
        source_code: str,
        status: str,
        note: str,
        import_id: int | None,
        now: datetime,
    ) -> PositionVersion: ...

    def get_current_version(self, position_id: int) -> PositionVersion | None: ...

    def list_versions(self, position_id: int) -> tuple[PositionVersion, ...]: ...

    def list_current_versions(
        self, position_ids: Sequence[int]
    ) -> tuple[PositionVersion, ...]: ...

    # ---- savings-pilot deposit records (pilot step 3) -----------------------

    def find_savings_deposit_by_request(
        self, *, owner_id: int | None, request_key: str
    ) -> SavingsDepositView | None: ...

    def insert_savings_deposit(
        self, values: SavingsDepositCreateInput, *, now: datetime
    ) -> SavingsDepositWriteResult: ...

    def get_savings_deposit(
        self, deposit_id: int, *, owner_scope: int | None
    ) -> SavingsDepositView | None: ...

    def list_savings_deposits(
        self, *, owner_scope: int | None, include_closed: bool
    ) -> tuple[SavingsDepositView, ...]: ...

    def correct_savings_deposit(
        self,
        deposit_id: int,
        values: SavingsDepositCorrectionInput,
        *,
        now: datetime,
    ) -> SavingsDepositView | None: ...

    def close_savings_deposit(
        self,
        deposit_id: int,
        *,
        closed_on: date | None,
        reason: str,
        now: datetime,
    ) -> SavingsDepositView | None: ...

    def extend_savings_deposit(
        self,
        deposit_id: int,
        values: SavingsDepositCreateInput,
        *,
        now: datetime,
    ) -> SavingsDepositExtensionResult | None: ...

    def list_savings_deposit_versions(
        self, deposit_id: int
    ) -> tuple[SavingsDepositVersion, ...]: ...

    # ---- imports (stage 4, step 2) ------------------------------------------

    def find_import(
        self, *, owner_id: int | None, account_id: int, content_hash: str
    ) -> ImportSession | None: ...

    def get_import(self, import_id: int) -> ImportSession | None: ...

    def insert_import(
        self,
        *,
        owner_id: int | None,
        account_id: int,
        filename: str,
        format: str,
        content_hash: str,
        mapping: dict,
        now: datetime,
    ) -> ImportSession: ...

    def insert_import_rows(
        self, *, import_id: int, rows: Sequence[ImportRowInput]
    ) -> tuple[ImportRow, ...]: ...

    def list_import_rows(self, import_id: int) -> tuple[ImportRow, ...]: ...

    def mark_row_imported(self, row_id: int, *, position_id: int) -> None: ...

    def mark_import_confirmed(
        self, import_id: int, *, report: dict, now: datetime
    ) -> ImportSession | None: ...

    # ---- FX rates (stage 4, step 3) ------------------------------------------

    def insert_fx_rate(
        self,
        *,
        owner_id: int | None,
        base_currency: str,
        quote_currency: str,
        rate: Decimal,
        as_of: date,
        source_code: str,
        now: datetime,
    ) -> FxRateRecord: ...

    def list_fx_rates(self, *, owner_scope: int | None) -> tuple[FxRateRecord, ...]: ...

    # ---- flows and transfers (stage 4, step 4) -------------------------------

    def insert_flow(
        self,
        *,
        account_id: int,
        kind: str,
        amount: Decimal,
        currency: str,
        occurred_on: date,
        note: str,
        source_code: str,
        now: datetime,
    ) -> CashFlow: ...

    def get_flow(self, flow_id: int) -> CashFlow | None: ...

    def list_flows(self, account_id: int) -> tuple[CashFlow, ...]: ...

    def list_external_flows(self, *, owner_scope: int | None) -> tuple[CashFlow, ...]:
        """Flows of the owner's accounts without an active transfer link —
        the external capital movement (S2.3). Flows of a cancelled transfer
        are external again."""
        ...

    def set_flow_transfer(self, flow_id: int, transfer_id: int | None) -> None: ...

    def insert_transfer(
        self,
        *,
        owner_id: int | None,
        outflow_id: int,
        inflow_id: int,
        note: str,
        now: datetime,
    ) -> Transfer: ...

    def get_transfer(self, transfer_id: int) -> Transfer | None: ...

    def get_transfer_by_flow(self, flow_id: int) -> Transfer | None: ...

    def list_transfers(self, *, owner_scope: int | None) -> tuple[Transfer, ...]: ...

    def cancel_transfer(self, transfer_id: int, *, now: datetime) -> Transfer | None: ...

    def list_versions_up_to(
        self, position_ids: Sequence[int], at: datetime
    ) -> tuple[PositionVersion, ...]: ...

    # ---- read-only connections (stage 4, step 6) -----------------------------

    def insert_connection(
        self,
        *,
        owner_id: int | None,
        account_id: int,
        provider: str,
        encrypted_token: str,
        scopes: tuple[str, ...],
        now: datetime,
    ) -> Connection: ...

    def get_connection(self, connection_id: int) -> Connection | None: ...

    def get_connection_secret(self, connection_id: int) -> str | None:
        """The stored token ciphertext — only for the sync path; the raw
        token never exists outside the provider call."""
        ...

    def list_connections(self, *, owner_scope: int | None) -> tuple[Connection, ...]: ...

    def list_syncable_connections(self) -> tuple[Connection, ...]:
        """All non-revoked connections of all owners — the periodic sync
        pass never touches revoked ones."""
        ...

    def set_connection_state(
        self,
        connection_id: int,
        *,
        status: str,
        last_error: str,
        now: datetime,
        synced: bool = False,
    ) -> Connection | None: ...

    def revoke_connection(self, connection_id: int, *, now: datetime) -> Connection | None:
        """Status `revoked`, token ciphertext wiped; the record stays."""
        ...

    # ---- reconciliation (stage 4, step 7) -------------------------------------

    def insert_reconciliation(
        self,
        *,
        account_id: int,
        position_id: int,
        expected: Decimal,
        actual: Decimal,
        status: str,
        note: str,
        source_code: str,
        now: datetime,
    ) -> Reconciliation: ...

    def get_reconciliation(self, reconciliation_id: int) -> Reconciliation | None: ...

    def list_reconciliations(self, account_id: int) -> tuple[Reconciliation, ...]: ...

    def resolve_reconciliation(
        self, reconciliation_id: int, *, resolution: str, now: datetime
    ) -> Reconciliation | None: ...
