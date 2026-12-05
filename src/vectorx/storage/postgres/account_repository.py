"""PostgreSQL persistence for the capital-accounts contour (stage 4).

Implements `vectorx.accounts.repository.AccountsRepository`. Position values
are append-only: `insert_position_version` never updates an existing row.
Scoped reads follow the stage-1 `_owned` convention.
"""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from vectorx.accounts.models import (
    Account,
    AccountKind,
    AccountStatus,
    AssetKind,
    CashFlow,
    Connection,
    ConnectionStatus,
    EntryStatus,
    FlowKind,
    ImportRow,
    ImportRowStatus,
    ImportSession,
    ImportStatus,
    Position,
    PositionVersion,
    Reconciliation,
    ReconciliationResolution,
    ReconciliationStatus,
    Transfer,
    TransferStatus,
)
from vectorx.accounts.repository import ImportRowInput
from vectorx.accounts.valuation import FxRateRecord
from vectorx.storage.postgres.account_models import (
    CapitalAccountRow,
    CapitalConnectionRow,
    CapitalFlowRow,
    CapitalFxRateRow,
    CapitalImportItemRow,
    CapitalImportRow,
    CapitalPositionRow,
    CapitalPositionVersionRow,
    CapitalReconciliationRow,
    CapitalTransferRow,
)


def _owned(row_owner_id: int | None, scope_owner_id: int | None) -> bool:
    return scope_owner_id is None or row_owner_id == scope_owner_id


class PostgresAccountsRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ---- accounts ---------------------------------------------------------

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
    ) -> Account:
        with Session(self._engine) as session:
            row = CapitalAccountRow(
                owner_id=owner_id,
                organization=organization,
                kind=kind,
                name=name,
                currency=currency,
                note=note,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _account_from_row(row)

    def find_account_by_identity(
        self,
        *,
        owner_id: int | None,
        organization: str,
        kind: str,
        name: str,
        currency: str,
    ) -> Account | None:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalAccountRow).where(
                    CapitalAccountRow.organization == organization,
                    CapitalAccountRow.kind == kind,
                    CapitalAccountRow.name == name,
                    CapitalAccountRow.currency == currency,
                    CapitalAccountRow.status == AccountStatus.ACTIVE.value,
                )
            ).all()
            for row in rows:
                if row.owner_id == owner_id:
                    return _account_from_row(row)
            return None

    def get_account(self, account_id: int, *, owner_scope: int | None) -> Account | None:
        with Session(self._engine) as session:
            row = session.get(CapitalAccountRow, account_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            return _account_from_row(row)

    def list_accounts(
        self, *, owner_scope: int | None, include_archived: bool
    ) -> tuple[Account, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalAccountRow).order_by(CapitalAccountRow.id)
            ).all()
            return tuple(
                _account_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
                and (include_archived or row.status == AccountStatus.ACTIVE.value)
            )

    def archive_account(self, account_id: int, *, now: datetime) -> Account | None:
        with Session(self._engine) as session:
            row = session.get(CapitalAccountRow, account_id)
            if row is None:
                return None
            row.status = AccountStatus.ARCHIVED.value
            row.archived_at = now
            session.commit()
            return _account_from_row(row)

    # ---- positions ----------------------------------------------------------

    def insert_position(
        self, *, account_id: int, asset_kind: str, asset_ref: str, unit: str, now: datetime
    ) -> Position:
        with Session(self._engine) as session:
            row = CapitalPositionRow(
                account_id=account_id,
                asset_kind=asset_kind,
                asset_ref=asset_ref,
                unit=unit,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _position_from_row(row)

    def get_position(self, position_id: int) -> Position | None:
        with Session(self._engine) as session:
            row = session.get(CapitalPositionRow, position_id)
            return _position_from_row(row) if row else None

    def get_position_by_identity(
        self, *, account_id: int, asset_kind: str, asset_ref: str, unit: str
    ) -> Position | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(CapitalPositionRow).where(
                    CapitalPositionRow.account_id == account_id,
                    CapitalPositionRow.asset_kind == asset_kind,
                    CapitalPositionRow.asset_ref == asset_ref,
                    CapitalPositionRow.unit == unit,
                )
            )
            return _position_from_row(row) if row else None

    def list_positions(self, account_id: int) -> tuple[Position, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalPositionRow)
                .where(CapitalPositionRow.account_id == account_id)
                .order_by(CapitalPositionRow.id)
            ).all()
            return tuple(_position_from_row(row) for row in rows)

    # ---- versions -----------------------------------------------------------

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
    ) -> PositionVersion:
        with Session(self._engine) as session:
            row = CapitalPositionVersionRow(
                position_id=position_id,
                version=version,
                supersedes_id=supersedes_id,
                quantity=quantity,
                price=price,
                price_currency=price_currency,
                price_as_of=price_as_of,
                source_code=source_code,
                status=status,
                note=note,
                import_id=import_id,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _version_from_row(row)

    def get_current_version(self, position_id: int) -> PositionVersion | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(CapitalPositionVersionRow)
                .where(CapitalPositionVersionRow.position_id == position_id)
                .order_by(CapitalPositionVersionRow.version.desc())
                .limit(1)
            )
            return _version_from_row(row) if row else None

    def list_current_versions(
        self, position_ids: Sequence[int]
    ) -> tuple[PositionVersion, ...]:
        if not position_ids:
            return ()
        with Session(self._engine) as session:
            latest = (
                select(
                    CapitalPositionVersionRow.position_id,
                    func.max(CapitalPositionVersionRow.version).label("max_version"),
                )
                .where(CapitalPositionVersionRow.position_id.in_(position_ids))
                .group_by(CapitalPositionVersionRow.position_id)
                .subquery()
            )
            rows = session.scalars(
                select(CapitalPositionVersionRow).join(
                    latest,
                    (CapitalPositionVersionRow.position_id == latest.c.position_id)
                    & (CapitalPositionVersionRow.version == latest.c.max_version),
                )
            ).all()
            return tuple(_version_from_row(row) for row in rows)

    def list_versions(self, position_id: int) -> tuple[PositionVersion, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalPositionVersionRow)
                .where(CapitalPositionVersionRow.position_id == position_id)
                .order_by(CapitalPositionVersionRow.version.desc())
            ).all()
            return tuple(_version_from_row(row) for row in rows)


    # ---- imports (stage 4, step 2) ------------------------------------------

    def find_import(
        self, *, owner_id: int | None, account_id: int, content_hash: str
    ) -> ImportSession | None:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalImportRow).where(
                    CapitalImportRow.account_id == account_id,
                    CapitalImportRow.content_hash == content_hash,
                )
            ).all()
            for row in rows:
                if row.owner_id == owner_id:
                    return _import_from_row(row)
            return None

    def get_import(self, import_id: int) -> ImportSession | None:
        with Session(self._engine) as session:
            row = session.get(CapitalImportRow, import_id)
            return _import_from_row(row) if row else None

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
    ) -> ImportSession:
        with Session(self._engine) as session:
            row = CapitalImportRow(
                owner_id=owner_id,
                account_id=account_id,
                filename=filename,
                format=format,
                content_hash=content_hash,
                mapping=mapping,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _import_from_row(row)

    def insert_import_rows(
        self, *, import_id: int, rows: Sequence[ImportRowInput]
    ) -> tuple[ImportRow, ...]:
        with Session(self._engine) as session:
            created = [
                CapitalImportItemRow(
                    import_id=import_id,
                    row_no=row.row_no,
                    status=row.status,
                    reason=row.reason,
                    payload=row.payload,
                )
                for row in rows
            ]
            session.add_all(created)
            session.commit()
            return tuple(_import_row_from_row(row) for row in created)

    def list_import_rows(self, import_id: int) -> tuple[ImportRow, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalImportItemRow)
                .where(CapitalImportItemRow.import_id == import_id)
                .order_by(CapitalImportItemRow.row_no)
            ).all()
            return tuple(_import_row_from_row(row) for row in rows)

    def mark_row_imported(self, row_id: int, *, position_id: int) -> None:
        with Session(self._engine) as session:
            row = session.get(CapitalImportItemRow, row_id)
            if row is not None:
                row.status = ImportRowStatus.IMPORTED.value
                row.position_id = position_id
                session.commit()

    def mark_import_confirmed(
        self, import_id: int, *, report: dict, now: datetime
    ) -> ImportSession | None:
        with Session(self._engine) as session:
            row = session.get(CapitalImportRow, import_id)
            if row is None:
                return None
            row.status = ImportStatus.CONFIRMED.value
            row.report = report
            row.confirmed_at = now
            session.commit()
            return _import_from_row(row)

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
    ) -> FxRateRecord:
        with Session(self._engine) as session:
            row = CapitalFxRateRow(
                owner_id=owner_id,
                base_currency=base_currency,
                quote_currency=quote_currency,
                rate=rate,
                as_of=as_of,
                source_code=source_code,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _fx_rate_from_row(row)

    def list_fx_rates(self, *, owner_scope: int | None) -> tuple[FxRateRecord, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalFxRateRow).order_by(CapitalFxRateRow.id)
            ).all()
            return tuple(
                _fx_rate_from_row(row) for row in rows if _owned(row.owner_id, owner_scope)
            )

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
    ) -> CashFlow:
        with Session(self._engine) as session:
            row = CapitalFlowRow(
                account_id=account_id,
                kind=kind,
                amount=amount,
                currency=currency,
                occurred_on=occurred_on,
                note=note,
                source_code=source_code,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _flow_from_row(row)

    def get_flow(self, flow_id: int) -> CashFlow | None:
        with Session(self._engine) as session:
            row = session.get(CapitalFlowRow, flow_id)
            return _flow_from_row(row) if row else None

    def list_flows(self, account_id: int) -> tuple[CashFlow, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalFlowRow)
                .where(CapitalFlowRow.account_id == account_id)
                .order_by(CapitalFlowRow.occurred_on, CapitalFlowRow.id)
            ).all()
            return tuple(_flow_from_row(row) for row in rows)

    def list_external_flows(self, *, owner_scope: int | None) -> tuple[CashFlow, ...]:
        """Flows without an active transfer link — the external capital
        movement; a cancelled transfer makes its flows external again."""
        with Session(self._engine) as session:
            active = (
                select(CapitalTransferRow.id)
                .where(CapitalTransferRow.status == TransferStatus.ACTIVE.value)
                .scalar_subquery()
            )
            rows = session.scalars(
                select(CapitalFlowRow)
                .join(CapitalAccountRow, CapitalFlowRow.account_id == CapitalAccountRow.id)
                .where(
                    (CapitalFlowRow.transfer_id.is_(None))
                    | (~CapitalFlowRow.transfer_id.in_(active))
                )
                .order_by(CapitalFlowRow.occurred_on, CapitalFlowRow.id)
            ).all()
            account_owners = {
                row.id: row.owner_id
                for row in session.scalars(select(CapitalAccountRow)).all()
            }
            return tuple(
                _flow_from_row(row)
                for row in rows
                if _owned(account_owners.get(row.account_id), owner_scope)
            )

    def set_flow_transfer(self, flow_id: int, transfer_id: int | None) -> None:
        with Session(self._engine) as session:
            row = session.get(CapitalFlowRow, flow_id)
            if row is not None:
                row.transfer_id = transfer_id
                session.commit()

    def insert_transfer(
        self,
        *,
        owner_id: int | None,
        outflow_id: int,
        inflow_id: int,
        note: str,
        now: datetime,
    ) -> Transfer:
        with Session(self._engine) as session:
            row = CapitalTransferRow(
                owner_id=owner_id,
                outflow_id=outflow_id,
                inflow_id=inflow_id,
                note=note,
                created_at=now,
            )
            session.add(row)
            session.flush()
            session.get(CapitalFlowRow, outflow_id).transfer_id = row.id
            session.get(CapitalFlowRow, inflow_id).transfer_id = row.id
            session.commit()
            return _transfer_from_row(row)

    def get_transfer(self, transfer_id: int) -> Transfer | None:
        with Session(self._engine) as session:
            row = session.get(CapitalTransferRow, transfer_id)
            return _transfer_from_row(row) if row else None

    def get_transfer_by_flow(self, flow_id: int) -> Transfer | None:
        with Session(self._engine) as session:
            flow = session.get(CapitalFlowRow, flow_id)
            if flow is None or flow.transfer_id is None:
                return None
            row = session.get(CapitalTransferRow, flow.transfer_id)
            return _transfer_from_row(row) if row else None

    def list_transfers(self, *, owner_scope: int | None) -> tuple[Transfer, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalTransferRow).order_by(CapitalTransferRow.id)
            ).all()
            return tuple(
                _transfer_from_row(row) for row in rows if _owned(row.owner_id, owner_scope)
            )

    def cancel_transfer(self, transfer_id: int, *, now: datetime) -> Transfer | None:
        with Session(self._engine) as session:
            row = session.get(CapitalTransferRow, transfer_id)
            if row is None:
                return None
            row.status = TransferStatus.CANCELLED.value
            row.cancelled_at = now
            session.commit()
            return _transfer_from_row(row)

    def list_versions_up_to(
        self, position_ids: Sequence[int], at: datetime
    ) -> tuple[PositionVersion, ...]:
        """The latest version per position recorded at or before `at` — the
        recorded-value history; entries after `at` never leak into the past."""
        if not position_ids:
            return ()
        with Session(self._engine) as session:
            latest = (
                select(
                    CapitalPositionVersionRow.position_id,
                    func.max(CapitalPositionVersionRow.version).label("max_version"),
                )
                .where(
                    CapitalPositionVersionRow.position_id.in_(position_ids),
                    CapitalPositionVersionRow.created_at <= at,
                )
                .group_by(CapitalPositionVersionRow.position_id)
                .subquery()
            )
            rows = session.scalars(
                select(CapitalPositionVersionRow).join(
                    latest,
                    (CapitalPositionVersionRow.position_id == latest.c.position_id)
                    & (CapitalPositionVersionRow.version == latest.c.max_version),
                )
            ).all()
            return tuple(_version_from_row(row) for row in rows)

    # ---- read-only connections (stage 4, step 6) ------------------------------

    def insert_connection(
        self,
        *,
        owner_id: int | None,
        account_id: int,
        provider: str,
        encrypted_token: str,
        scopes: tuple[str, ...],
        now: datetime,
    ) -> Connection:
        with Session(self._engine) as session:
            row = CapitalConnectionRow(
                owner_id=owner_id,
                account_id=account_id,
                provider=provider,
                encrypted_token=encrypted_token,
                scopes=list(scopes),
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _connection_from_row(row)

    def get_connection(self, connection_id: int) -> Connection | None:
        with Session(self._engine) as session:
            row = session.get(CapitalConnectionRow, connection_id)
            return _connection_from_row(row) if row else None

    def get_connection_secret(self, connection_id: int) -> str | None:
        with Session(self._engine) as session:
            row = session.get(CapitalConnectionRow, connection_id)
            return row.encrypted_token if row else None

    def list_connections(self, *, owner_scope: int | None) -> tuple[Connection, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalConnectionRow).order_by(CapitalConnectionRow.id)
            ).all()
            return tuple(
                _connection_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

    def list_syncable_connections(self) -> tuple[Connection, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalConnectionRow)
                .where(CapitalConnectionRow.status != ConnectionStatus.REVOKED.value)
                .order_by(CapitalConnectionRow.id)
            ).all()
            return tuple(_connection_from_row(row) for row in rows)

    def set_connection_state(
        self,
        connection_id: int,
        *,
        status: str,
        last_error: str,
        now: datetime,
        synced: bool = False,
    ) -> Connection | None:
        with Session(self._engine) as session:
            row = session.get(CapitalConnectionRow, connection_id)
            if row is None:
                return None
            row.status = status
            row.last_error = last_error
            if synced:
                row.last_synced_at = now
            session.commit()
            return _connection_from_row(row)

    def revoke_connection(self, connection_id: int, *, now: datetime) -> Connection | None:
        with Session(self._engine) as session:
            row = session.get(CapitalConnectionRow, connection_id)
            if row is None:
                return None
            row.status = ConnectionStatus.REVOKED.value
            row.revoked_at = now
            row.encrypted_token = None
            session.commit()
            return _connection_from_row(row)

    # ---- reconciliation (stage 4, step 7) --------------------------------------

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
    ) -> Reconciliation:
        with Session(self._engine) as session:
            row = CapitalReconciliationRow(
                account_id=account_id,
                position_id=position_id,
                expected=expected,
                actual=actual,
                status=status,
                note=note,
                source_code=source_code,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _reconciliation_from_row(row)

    def get_reconciliation(self, reconciliation_id: int) -> Reconciliation | None:
        with Session(self._engine) as session:
            row = session.get(CapitalReconciliationRow, reconciliation_id)
            return _reconciliation_from_row(row) if row else None

    def list_reconciliations(self, account_id: int) -> tuple[Reconciliation, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(CapitalReconciliationRow)
                .where(CapitalReconciliationRow.account_id == account_id)
                .order_by(CapitalReconciliationRow.id.desc())
            ).all()
            return tuple(_reconciliation_from_row(row) for row in rows)

    def resolve_reconciliation(
        self, reconciliation_id: int, *, resolution: str, now: datetime
    ) -> Reconciliation | None:
        with Session(self._engine) as session:
            row = session.get(CapitalReconciliationRow, reconciliation_id)
            if row is None:
                return None
            row.status = ReconciliationStatus.RESOLVED.value
            row.resolution = resolution
            row.resolved_at = now
            session.commit()
            return _reconciliation_from_row(row)


def _connection_from_row(row: CapitalConnectionRow) -> Connection:
    return Connection(
        id=row.id,
        owner_id=row.owner_id,
        account_id=row.account_id,
        provider=row.provider,
        status=ConnectionStatus(row.status),
        scopes=tuple(row.scopes),
        last_synced_at=row.last_synced_at,
        last_error=row.last_error,
        created_at=row.created_at,
        revoked_at=row.revoked_at,
    )


def _reconciliation_from_row(row: CapitalReconciliationRow) -> Reconciliation:
    return Reconciliation(
        id=row.id,
        account_id=row.account_id,
        position_id=row.position_id,
        expected=row.expected,
        actual=row.actual,
        status=ReconciliationStatus(row.status),
        resolution=ReconciliationResolution(row.resolution) if row.resolution else None,
        note=row.note,
        source_code=row.source_code,
        created_at=row.created_at,
        resolved_at=row.resolved_at,
    )


def _account_from_row(row: CapitalAccountRow) -> Account:
    return Account(
        id=row.id,
        owner_id=row.owner_id,
        organization=row.organization,
        kind=AccountKind(row.kind),
        name=row.name,
        currency=row.currency,
        status=AccountStatus(row.status),
        note=row.note,
        created_at=row.created_at,
        archived_at=row.archived_at,
    )


def _position_from_row(row: CapitalPositionRow) -> Position:
    return Position(
        id=row.id,
        account_id=row.account_id,
        asset_kind=AssetKind(row.asset_kind),
        asset_ref=row.asset_ref,
        unit=row.unit,
        created_at=row.created_at,
    )


def _version_from_row(row: CapitalPositionVersionRow) -> PositionVersion:
    return PositionVersion(
        id=row.id,
        position_id=row.position_id,
        version=row.version,
        supersedes_id=row.supersedes_id,
        quantity=row.quantity,
        price=row.price,
        price_currency=row.price_currency,
        price_as_of=row.price_as_of,
        source_code=row.source_code,
        status=EntryStatus(row.status),
        note=row.note,
        import_id=row.import_id,
        created_at=row.created_at,
    )

def _import_from_row(row: CapitalImportRow) -> ImportSession:
    return ImportSession(
        id=row.id,
        owner_id=row.owner_id,
        account_id=row.account_id,
        filename=row.filename,
        format=row.format,
        content_hash=row.content_hash,
        mapping=row.mapping,
        status=ImportStatus(row.status),
        report=row.report,
        created_at=row.created_at,
        confirmed_at=row.confirmed_at,
    )


def _import_row_from_row(row: CapitalImportItemRow) -> ImportRow:
    return ImportRow(
        id=row.id,
        import_id=row.import_id,
        row_no=row.row_no,
        status=ImportRowStatus(row.status),
        reason=row.reason,
        payload=row.payload,
        position_id=row.position_id,
    )


def _fx_rate_from_row(row: CapitalFxRateRow) -> FxRateRecord:
    return FxRateRecord(
        id=row.id,
        owner_id=row.owner_id,
        base_currency=row.base_currency,
        quote_currency=row.quote_currency,
        rate=row.rate,
        as_of=row.as_of,
        source_code=row.source_code,
        created_at=row.created_at,
    )


def _flow_from_row(row: CapitalFlowRow) -> CashFlow:
    return CashFlow(
        id=row.id,
        account_id=row.account_id,
        kind=FlowKind(row.kind),
        amount=row.amount,
        currency=row.currency,
        occurred_on=row.occurred_on,
        note=row.note,
        transfer_id=row.transfer_id,
        source_code=row.source_code,
        created_at=row.created_at,
    )


def _transfer_from_row(row: CapitalTransferRow) -> Transfer:
    return Transfer(
        id=row.id,
        owner_id=row.owner_id,
        outflow_id=row.outflow_id,
        inflow_id=row.inflow_id,
        status=TransferStatus(row.status),
        note=row.note,
        created_at=row.created_at,
        cancelled_at=row.cancelled_at,
    )
