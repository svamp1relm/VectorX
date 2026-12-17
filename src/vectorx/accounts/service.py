"""Application service of the capital-accounts contour (stage 4, steps 1–2).

Manual entry is the baseline way of accounting (S2.1): validation rejects
invalid numbers/currencies, a correction appends a new version instead of
rewriting history, archiving requires an explicit confirmation and drafts
stay excluded from any aggregate. File imports (S2.2) are preview-first and
idempotent by content hash: nothing is applied before an explicit
confirmation, duplicates are reported and never merged silently. No value is
ever substituted with a zero.
"""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal

from vectorx.accounts.dashboard import (
    AccountDashboardEntry,
    CapitalDashboard,
    compute_shares,
    summarize_completeness,
    summarize_movements,
)
from vectorx.accounts.errors import (
    ACCOUNT_ARCHIVED,
    CONFIRMATION_REQUIRED,
    CONTRADICTORY_VALUES,
    DUPLICATE_VALUE,
    FIELD_REQUIRED,
    FLOW_ALREADY_LINKED,
    IDEMPOTENCY_CONFLICT,
    IMPORT_HAS_ERRORS,
    INVALID_AMOUNT,
    INVALID_CURRENCY,
    INVALID_PERIOD,
    AccountsError,
    AccountsNotFoundError,
)
from vectorx.accounts.imports import map_rows, parse_csv_rows
from vectorx.accounts.models import (
    MANUAL_SOURCE_CODE,
    Account,
    AccountKind,
    AccountStatus,
    AssetKind,
    CashFlow,
    ConnectionStatus,
    EntryStatus,
    FlowKind,
    ImportPreview,
    ImportRowStatus,
    ImportSession,
    ImportStatus,
    Position,
    PositionVersion,
    PositionView,
    Reconciliation,
    ReconciliationResolution,
    ReconciliationStatus,
    SavingsDeposit,
    SavingsDepositCorrectionInput,
    SavingsDepositCreateInput,
    SavingsDepositExtensionResult,
    SavingsDepositStatus,
    SavingsDepositVersion,
    SavingsDepositView,
    SavingsDepositWriteResult,
    Transfer,
    TransferStatus,
    utc_now,
)
from vectorx.accounts.parsing import (
    parse_currency as _parse_currency,
)
from vectorx.accounts.parsing import (
    parse_decimal as _parse_decimal,
)
from vectorx.accounts.parsing import (
    parse_enum as _parse_enum,
)
from vectorx.accounts.parsing import (
    parse_position_values as _parse_values,
)
from vectorx.accounts.repository import AccountsRepository, ImportRowInput
from vectorx.accounts.valuation import (
    AccountValuation,
    FxRateRecord,
    ValuationStatus,
    valuate_position,
)
from vectorx.catalog.money import CALCULATION_CONTEXT


class AccountsService:
    def __init__(
        self, repository: AccountsRepository, now: Callable[[], datetime] = utc_now
    ) -> None:
        self._repository = repository
        self._now = now

    # ---- accounts ---------------------------------------------------------

    def create_account(
        self,
        *,
        owner_id: int | None,
        organization: str,
        kind: str,
        name: str,
        currency: str,
        note: str = "",
        allow_duplicate: bool = False,
    ) -> Account:
        _parse_enum(AccountKind, kind, "kind")
        currency = _parse_currency(currency)
        if not name.strip():
            raise AccountsError(FIELD_REQUIRED, "account name is required")
        if not allow_duplicate:
            duplicate = self._repository.find_account_by_identity(
                owner_id=owner_id,
                organization=organization,
                kind=kind,
                name=name,
                currency=currency,
            )
            if duplicate is not None:
                raise AccountsError(
                    DUPLICATE_VALUE,
                    f"account {name!r} ({organization!r}, {kind}, {currency}) already exists "
                    f"as #{duplicate.id}; pass allow_duplicate to create a separate record",
                )
        return self._repository.insert_account(
            owner_id=owner_id,
            organization=organization,
            kind=kind,
            name=name,
            currency=currency,
            note=note,
            now=self._now(),
        )

    def get_account(self, account_id: int, *, owner_scope: int | None) -> Account:
        account = self._repository.get_account(account_id, owner_scope=owner_scope)
        if account is None:
            raise AccountsNotFoundError(f"account {account_id} not found")
        return account

    def list_accounts(
        self, *, owner_scope: int | None, include_archived: bool = False
    ) -> tuple[Account, ...]:
        return self._repository.list_accounts(
            owner_scope=owner_scope, include_archived=include_archived
        )

    def archive_account(
        self, account_id: int, *, owner_scope: int | None, confirmed: bool
    ) -> Account:
        """Archiving needs an explicit confirmation and preserves the record
        with its full history (S2.1)."""
        account = self.get_account(account_id, owner_scope=owner_scope)
        if account.status == AccountStatus.ARCHIVED:
            return account
        if not confirmed:
            raise AccountsError(
                CONFIRMATION_REQUIRED,
                f"archiving account {account_id} requires an explicit confirmation",
            )
        archived = self._repository.archive_account(account_id, now=self._now())
        if archived is None:  # pragma: no cover - guarded by get_account
            raise AccountsNotFoundError(f"account {account_id} not found")
        return archived

    # ---- positions ----------------------------------------------------------

    def add_position(
        self,
        *,
        account_id: int,
        owner_scope: int | None,
        asset_kind: str,
        asset_ref: str,
        unit: str,
        quantity: str,
        price: str | None = None,
        price_currency: str | None = None,
        price_as_of: date | None = None,
        status: str = EntryStatus.CONFIRMED.value,
        note: str = "",
        source_code: str = MANUAL_SOURCE_CODE,
    ) -> PositionView:
        account = self.get_account(account_id, owner_scope=owner_scope)
        if account.status == AccountStatus.ARCHIVED:
            raise AccountsError(
                ACCOUNT_ARCHIVED, f"account {account_id} is archived; positions are read-only"
            )
        _parse_enum(AssetKind, asset_kind, "asset_kind")
        _parse_enum(EntryStatus, status, "status")
        if not asset_ref.strip():
            raise AccountsError(FIELD_REQUIRED, "asset_ref is required")
        if not unit.strip():
            raise AccountsError(FIELD_REQUIRED, "unit is required")
        duplicate = self._repository.get_position_by_identity(
            account_id=account_id, asset_kind=asset_kind, asset_ref=asset_ref, unit=unit
        )
        if duplicate is not None:
            raise AccountsError(
                DUPLICATE_VALUE,
                f"position ({asset_kind}, {asset_ref!r}, {unit}) already exists as "
                f"#{duplicate.id}; use a correction to change its value",
            )
        quantity_value, price_value, price_currency = _parse_values(
            quantity, price, price_currency, price_as_of
        )
        position = self._repository.insert_position(
            account_id=account_id,
            asset_kind=asset_kind,
            asset_ref=asset_ref,
            unit=unit,
            now=self._now(),
        )
        version = self._insert_version(
            position_id=position.id,
            version=1,
            supersedes_id=None,
            quantity=quantity_value,
            price=price_value,
            price_currency=price_currency,
            price_as_of=price_as_of,
            source_code=source_code,
            status=status,
            note=note,
            import_id=None,
        )
        return PositionView(position=position, current=version)

    def correct_position(
        self,
        *,
        position_id: int,
        owner_scope: int | None,
        quantity: str,
        price: str | None = None,
        price_currency: str | None = None,
        price_as_of: date | None = None,
        note: str = "",
    ) -> PositionVersion:
        """A correction appends version N+1 superseding the current one; the
        previous version stays untouched in the history."""
        position = self._require_position(position_id, owner_scope=owner_scope)
        account = self.get_account(position.account_id, owner_scope=owner_scope)
        if account.status == AccountStatus.ARCHIVED:
            raise AccountsError(
                ACCOUNT_ARCHIVED,
                f"account {account.id} is archived; corrections are forbidden",
            )
        current = self._repository.get_current_version(position_id)
        if current is None:  # pragma: no cover - a position always has version 1
            raise AccountsNotFoundError(f"position {position_id} has no versions")
        quantity_value, price_value, price_currency = _parse_values(
            quantity, price, price_currency, price_as_of
        )
        return self._insert_version(
            position_id=position_id,
            version=current.version + 1,
            supersedes_id=current.id,
            quantity=quantity_value,
            price=price_value,
            price_currency=price_currency,
            price_as_of=price_as_of,
            source_code=current.source_code,
            status=current.status.value,
            note=note,
            import_id=None,
        )

    def list_positions(
        self, account_id: int, *, owner_scope: int | None
    ) -> tuple[PositionView, ...]:
        self.get_account(account_id, owner_scope=owner_scope)
        positions = self._repository.list_positions(account_id)
        versions = {
            version.position_id: version
            for version in self._repository.list_current_versions(
                [position.id for position in positions]
            )
        }
        return tuple(
            PositionView(position=position, current=versions[position.id])
            for position in positions
            if position.id in versions
        )

    def position_history(
        self, position_id: int, *, owner_scope: int | None
    ) -> tuple[PositionVersion, ...]:
        self._require_position(position_id, owner_scope=owner_scope)
        return self._repository.list_versions(position_id)

    # ---- savings-pilot deposit records (pilot step 3) -----------------------

    def add_savings_deposit(
        self,
        *,
        owner_id: int | None,
        owner_scope: int | None,
        request_key: str,
        organization: str,
        product_name: str,
        amount: str,
        maturity_date: date,
        opening_date: date | None = None,
        deposit_terms_id: int | None = None,
        note: str = "",
    ) -> SavingsDepositView:
        """Record an actually opened deposit after the participant's confirmation.

        Account, position, current amount and maturity metadata are written by
        one repository transaction. A repeated request key returns the same
        record; the same key with another payload is an explicit conflict.
        """
        values = self._validated_savings_create(
            owner_id=owner_id,
            request_key=request_key,
            organization=organization,
            product_name=product_name,
            amount=amount,
            maturity_date=maturity_date,
            opening_date=opening_date,
            deposit_terms_id=deposit_terms_id,
            note=note,
        )
        existing = self._repository.find_savings_deposit_by_request(
            owner_id=owner_id, request_key=request_key
        )
        if existing is not None:
            self._require_same_request(existing.deposit, values.request_hash)
            return existing
        result = self._repository.insert_savings_deposit(values, now=self._now())
        if not result.created:
            self._require_same_request(result.view.deposit, values.request_hash)
        return result.view

    def get_savings_deposit(
        self, deposit_id: int, *, owner_scope: int | None
    ) -> SavingsDepositView:
        view = self._repository.get_savings_deposit(deposit_id, owner_scope=owner_scope)
        if view is None:
            raise AccountsNotFoundError(f"savings deposit {deposit_id} not found")
        return view

    def list_savings_deposits(
        self, *, owner_scope: int | None, include_closed: bool = False
    ) -> tuple[SavingsDepositView, ...]:
        return self._repository.list_savings_deposits(
            owner_scope=owner_scope, include_closed=include_closed
        )

    def correct_savings_deposit(
        self,
        deposit_id: int,
        *,
        owner_scope: int | None,
        organization: str,
        product_name: str,
        amount: str,
        maturity_date: date | None = None,
        opening_date: date | None = None,
        deposit_terms_id: int | None = None,
        note: str = "",
    ) -> SavingsDepositView:
        """Correct a recorded deposit; amount and metadata histories are appended.

        This also allows completing a legacy deposit record whose maturity date
        was previously unknown.
        """
        current = self.get_savings_deposit(deposit_id, owner_scope=owner_scope)
        if current.deposit.status != SavingsDepositStatus.ACTIVE:
            raise AccountsError(
                CONTRADICTORY_VALUES,
                f"savings deposit {deposit_id} is {current.deposit.status.value}; "
                "only an active deposit can be corrected",
            )
        currency, amount_value = self._validated_savings_values(amount)
        self._validated_savings_dates(
            opening_date=opening_date, maturity_date=maturity_date
        )
        if not organization.strip():
            raise AccountsError(FIELD_REQUIRED, "bank_name is required")
        values = SavingsDepositCorrectionInput(
            organization=organization.strip(),
            product_name=product_name.strip(),
            amount=amount_value,
            currency=currency,
            opening_date=opening_date,
            maturity_date=maturity_date,
            deposit_terms_id=deposit_terms_id,
            note=note,
        )
        corrected = self._repository.correct_savings_deposit(
            deposit_id, values, now=self._now()
        )
        if corrected is None:  # pragma: no cover - guarded by get
            raise AccountsNotFoundError(f"savings deposit {deposit_id} not found")
        return corrected

    def close_savings_deposit(
        self,
        deposit_id: int,
        *,
        owner_scope: int | None,
        confirmed: bool,
        closed_on: date | None = None,
        reason: str = "",
    ) -> SavingsDepositView:
        """Mark the deposit closed. Maturity itself never performs this action."""
        current = self.get_savings_deposit(deposit_id, owner_scope=owner_scope)
        if current.deposit.status != SavingsDepositStatus.ACTIVE:
            return current
        if not confirmed:
            raise AccountsError(
                CONFIRMATION_REQUIRED,
                f"closing savings deposit {deposit_id} requires an explicit confirmation",
            )
        if closed_on is not None and closed_on > self._now().date():
            raise AccountsError(
                INVALID_PERIOD, "closed_on cannot be in the future"
            )
        closed = self._repository.close_savings_deposit(
            deposit_id,
            closed_on=closed_on,
            reason=reason,
            now=self._now(),
        )
        if closed is None:  # pragma: no cover - guarded by get
            raise AccountsNotFoundError(f"savings deposit {deposit_id} not found")
        return closed

    def extend_savings_deposit(
        self,
        deposit_id: int,
        *,
        owner_id: int | None,
        owner_scope: int | None,
        request_key: str,
        organization: str,
        product_name: str,
        amount: str,
        maturity_date: date,
        opening_date: date | None = None,
        deposit_terms_id: int | None = None,
        note: str = "",
        confirmed: bool = False,
    ) -> SavingsDepositExtensionResult:
        """Replace an active deposit with a newly confirmed deposit in one transaction."""
        current = self.get_savings_deposit(deposit_id, owner_scope=owner_scope)
        if current.deposit.request_key == request_key:
            raise AccountsError(
                CONTRADICTORY_VALUES,
                "extension request_key must differ from the old deposit request_key",
            )
        values = self._validated_savings_create(
            owner_id=owner_id,
            request_key=request_key,
            organization=organization,
            product_name=product_name,
            amount=amount,
            maturity_date=maturity_date,
            opening_date=opening_date,
            deposit_terms_id=deposit_terms_id,
            note=note,
        )
        existing = self._repository.find_savings_deposit_by_request(
            owner_id=owner_id, request_key=request_key
        )
        if existing is not None:
            self._require_same_request(existing.deposit, values.request_hash)
            if current.deposit.status == SavingsDepositStatus.ACTIVE:
                raise AccountsError(
                    CONTRADICTORY_VALUES,
                    "extension request_key is already used by another deposit",
                )
        if not confirmed:
            raise AccountsError(
                CONFIRMATION_REQUIRED,
                f"extending savings deposit {deposit_id} requires an explicit confirmation",
            )
        if current.deposit.status != SavingsDepositStatus.ACTIVE:
            if (
                existing is not None
                and current.deposit.status == SavingsDepositStatus.EXTENDED
            ):
                return SavingsDepositExtensionResult(
                    old=current,
                    new=SavingsDepositWriteResult(view=existing, created=False),
                )
            raise AccountsError(
                CONTRADICTORY_VALUES,
                f"savings deposit {deposit_id} is {current.deposit.status.value}; "
                "only an active deposit can be extended",
            )
        result = self._repository.extend_savings_deposit(
            deposit_id, values, now=self._now()
        )
        if result is None:  # pragma: no cover - guarded by get
            raise AccountsNotFoundError(f"savings deposit {deposit_id} not found")
        if not result.new.created:
            self._require_same_request(
                result.new.view.deposit, values.request_hash
            )
        return result

    def savings_deposit_history(
        self, deposit_id: int, *, owner_scope: int | None
    ) -> tuple[SavingsDepositVersion, ...]:
        self.get_savings_deposit(deposit_id, owner_scope=owner_scope)
        return self._repository.list_savings_deposit_versions(deposit_id)

    def _validated_savings_create(
        self,
        *,
        owner_id: int | None,
        request_key: str,
        organization: str,
        product_name: str,
        amount: str,
        maturity_date: date,
        opening_date: date | None,
        deposit_terms_id: int | None,
        note: str,
    ) -> SavingsDepositCreateInput:
        currency, amount_value = self._validated_savings_values(amount)
        self._validated_savings_dates(
            opening_date=opening_date, maturity_date=maturity_date
        )
        if not organization.strip():
            raise AccountsError(FIELD_REQUIRED, "bank_name is required")
        if not (8 <= len(request_key) <= 64) or any(
            character.isspace() for character in request_key
        ):
            raise AccountsError(
                FIELD_REQUIRED,
                "request_key must contain 8–64 non-whitespace characters",
            )
        values = SavingsDepositCreateInput(
            owner_id=owner_id,
            request_key=request_key,
            request_hash=self._savings_request_hash(
                request_key=request_key,
                organization=organization,
                product_name=product_name,
                amount=amount,
                maturity_date=maturity_date,
                opening_date=opening_date,
                deposit_terms_id=deposit_terms_id,
                note=note,
            ),
            organization=organization.strip(),
            product_name=product_name.strip(),
            amount=amount_value,
            currency=currency,
            opening_date=opening_date,
            maturity_date=maturity_date,
            deposit_terms_id=deposit_terms_id,
            note=note,
        )
        return values

    def _validated_savings_values(self, amount: str) -> tuple[str, Decimal]:
        amount_value = _parse_decimal(amount, "amount")
        if amount_value <= 0:
            raise AccountsError(INVALID_AMOUNT, f"amount must be positive, got {amount!r}")
        currency = _parse_currency("RUB")
        return currency, amount_value

    @staticmethod
    def _validated_savings_dates(
        *, opening_date: date | None, maturity_date: date | None
    ) -> None:
        if (
            opening_date is not None
            and maturity_date is not None
            and maturity_date <= opening_date
        ):
            raise AccountsError(
                INVALID_PERIOD, "maturity_date must be after opening_date"
            )

    @staticmethod
    def _savings_request_hash(
        *,
        request_key: str,
        organization: str,
        product_name: str,
        amount: str,
        maturity_date: date,
        opening_date: date | None,
        deposit_terms_id: int | None,
        note: str,
    ) -> str:
        canonical = json.dumps(
            {
                "request_key": request_key,
                "organization": organization.strip(),
                "product_name": product_name.strip(),
                "amount": str(_parse_decimal(amount, "amount")),
                "maturity_date": maturity_date.isoformat(),
                "opening_date": opening_date.isoformat() if opening_date else None,
                "deposit_terms_id": deposit_terms_id,
                "note": note,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @staticmethod
    def _require_same_request(
        deposit: SavingsDeposit, request_hash: str
    ) -> None:
        if deposit.request_hash != request_hash:
            raise AccountsError(
                IDEMPOTENCY_CONFLICT,
                f"request_key {deposit.request_key!r} was already used with another payload",
            )

    # ---- imports (step 2) ---------------------------------------------------

    def create_import(
        self,
        *,
        owner_id: int | None,
        account_id: int,
        owner_scope: int | None,
        filename: str,
        content: str,
        mapping: dict[str, str] | None = None,
    ) -> ImportPreview:
        """Parse and validate a positions file into a preview; nothing is
        applied yet (S2.2). Re-uploading identical content for the same
        account returns the existing session (idempotency by content hash)."""
        account = self.get_account(account_id, owner_scope=owner_scope)
        if account.status == AccountStatus.ARCHIVED:
            raise AccountsError(
                ACCOUNT_ARCHIVED, f"account {account_id} is archived; imports are forbidden"
            )
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        existing = self._repository.find_import(
            owner_id=owner_id, account_id=account_id, content_hash=digest
        )
        if existing is not None:
            return ImportPreview(
                session=existing, rows=self._repository.list_import_rows(existing.id)
            )

        mapping = mapping or {}
        header, raw_rows = parse_csv_rows(content)
        parsed = map_rows(header, raw_rows, mapping)
        existing_identities = {
            (p.asset_kind.value, p.asset_ref, p.unit)
            for p in self._repository.list_positions(account_id)
        }
        seen_in_file: set[tuple[str, str, str]] = set()
        row_inputs: list[ImportRowInput] = []
        for row in parsed:
            status, reason = self._validate_import_row(row.values, existing_identities, seen_in_file)
            row_inputs.append(
                ImportRowInput(row_no=row.row_no, status=status, reason=reason, payload=row.values)
            )
        session = self._repository.insert_import(
            owner_id=owner_id,
            account_id=account_id,
            filename=filename,
            format="csv",
            content_hash=digest,
            mapping=mapping,
            now=self._now(),
        )
        rows = self._repository.insert_import_rows(import_id=session.id, rows=row_inputs)
        return ImportPreview(session=session, rows=rows)

    def get_import(self, import_id: int, *, owner_scope: int | None) -> ImportPreview:
        session = self._require_import(import_id, owner_scope=owner_scope)
        return ImportPreview(
            session=session, rows=self._repository.list_import_rows(session.id)
        )

    def confirm_import(
        self, import_id: int, *, owner_scope: int | None, mode: str
    ) -> ImportPreview:
        """Apply the previewed rows after an explicit confirmation. `all`
        requires an error-free file; `valid_only` imports the valid subset.
        Duplicates are skipped and reported, never merged. Re-confirming a
        confirmed session returns the stored report without side effects."""
        session = self._require_import(import_id, owner_scope=owner_scope)
        if session.status == ImportStatus.CONFIRMED:
            return ImportPreview(
                session=session, rows=self._repository.list_import_rows(session.id)
            )
        account = self.get_account(session.account_id, owner_scope=owner_scope)
        if account.status == AccountStatus.ARCHIVED:
            raise AccountsError(
                ACCOUNT_ARCHIVED,
                f"account {account.id} is archived; imports are forbidden",
            )
        if mode not in ("all", "valid_only"):
            raise AccountsError(FIELD_REQUIRED, f"unknown import mode {mode!r}")
        rows = self._repository.list_import_rows(session.id)
        errors = [row for row in rows if row.status == ImportRowStatus.ERROR]
        if mode == "all" and errors:
            raise AccountsError(
                IMPORT_HAS_ERRORS,
                f"{len(errors)} rows have errors; fix the file or confirm with valid_only",
            )

        added = 0
        for row in rows:
            if row.status != ImportRowStatus.VALID:
                continue
            values = row.payload
            duplicate = self._repository.get_position_by_identity(
                account_id=account.id,
                asset_kind=values["asset_kind"],
                asset_ref=values["asset_ref"],
                unit=values["unit"],
            )
            if duplicate is not None:
                continue  # appeared between preview and confirm; never merge
            position = self._repository.insert_position(
                account_id=account.id,
                asset_kind=values["asset_kind"],
                asset_ref=values["asset_ref"],
                unit=values["unit"],
                now=self._now(),
            )
            price_as_of = date.fromisoformat(values["price_as_of"]) if values["price_as_of"] else None
            self._insert_version(
                position_id=position.id,
                version=1,
                supersedes_id=None,
                quantity=Decimal(values["quantity"]),
                price=Decimal(values["price"]) if values["price"] else None,
                price_currency=values["price_currency"].upper() or None,
                price_as_of=price_as_of,
                source_code=MANUAL_SOURCE_CODE,
                status=EntryStatus.CONFIRMED.value,
                note=values["note"],
                import_id=session.id,
            )
            self._repository.mark_row_imported(row.id, position_id=position.id)
            added += 1

        report = {
            "total_rows": len(rows),
            "added": added,
            "duplicates_skipped": sum(
                1 for row in rows if row.status == ImportRowStatus.DUPLICATE
            ),
            "errors_skipped": len(errors),
        }
        confirmed = self._repository.mark_import_confirmed(
            session.id, report=report, now=self._now()
        )
        return ImportPreview(
            session=confirmed, rows=self._repository.list_import_rows(session.id)
        )

    # ---- FX rates and valuation (step 3) -------------------------------------

    def add_fx_rate(
        self,
        *,
        owner_id: int | None,
        base_currency: str,
        quote_currency: str,
        rate: str,
        as_of: date,
        source_code: str = MANUAL_SOURCE_CODE,
    ) -> FxRateRecord:
        """Store a confirmed conversion rate (S2.1: явный курс с источником).
        Only such rates are ever used for valuation."""
        base = _parse_currency(base_currency)
        quote = _parse_currency(quote_currency)
        if base == quote:
            raise AccountsError(
                INVALID_CURRENCY, f"FX rate with identical currencies {base!r} is meaningless"
            )
        rate_value = _parse_decimal(rate, "rate")
        if rate_value <= 0:
            raise AccountsError(INVALID_AMOUNT, f"FX rate must be positive, got {rate!r}")
        return self._repository.insert_fx_rate(
            owner_id=owner_id,
            base_currency=base,
            quote_currency=quote,
            rate=rate_value,
            as_of=as_of,
            source_code=source_code,
            now=self._now(),
        )

    def list_fx_rates(self, *, owner_scope: int | None) -> tuple[FxRateRecord, ...]:
        return self._repository.list_fx_rates(owner_scope=owner_scope)

    def valuate_account(
        self,
        account_id: int,
        *,
        owner_scope: int | None,
        target_currency: str = "RUB",
        on_date: date | None = None,
    ) -> AccountValuation:
        """Valuate an account's current positions into the target currency.
        Positions without a confirmed price or FX rate stay unvalued with a
        machine reason and make the total explicitly incomplete (S2.3)."""
        target = _parse_currency(target_currency)
        as_of = on_date or self._now().date()
        self.get_account(account_id, owner_scope=owner_scope)
        views = self.list_positions(account_id, owner_scope=owner_scope)
        rates = self._repository.list_fx_rates(owner_scope=owner_scope)
        valuations = tuple(
            valuate_position(
                view.position,
                view.current,
                target_currency=target,
                fx_rates=rates,
                on_date=as_of,
            )
            for view in views
        )
        valued = [v for v in valuations if v.status == ValuationStatus.OK]
        total: Decimal | None = None
        for valuation in valued:
            assert valuation.value_target is not None
            total = (
                valuation.value_target
                if total is None
                else CALCULATION_CONTEXT.add(total, valuation.value_target)
            )
        return AccountValuation(
            account_id=account_id,
            target_currency=target,
            as_of=as_of,
            total=total,
            complete=len(valued) == len(valuations),
            positions=valuations,
        )

    # ---- flows, transfers, valuation history (step 4) -------------------------

    def add_flow(
        self,
        *,
        account_id: int,
        owner_scope: int | None,
        kind: str,
        amount: str,
        currency: str,
        occurred_on: date,
        note: str = "",
        source_code: str = MANUAL_SOURCE_CODE,
    ) -> CashFlow:
        account = self.get_account(account_id, owner_scope=owner_scope)
        if account.status == AccountStatus.ARCHIVED:
            raise AccountsError(
                ACCOUNT_ARCHIVED, f"account {account_id} is archived; flows are read-only"
            )
        _parse_enum(FlowKind, kind, "kind")
        amount_value = _parse_decimal(amount, "amount")
        if amount_value <= 0:
            raise AccountsError(INVALID_AMOUNT, f"flow amount must be positive, got {amount!r}")
        return self._repository.insert_flow(
            account_id=account_id,
            kind=kind,
            amount=amount_value,
            currency=_parse_currency(currency),
            occurred_on=occurred_on,
            note=note,
            source_code=source_code,
            now=self._now(),
        )

    def list_flows(
        self, account_id: int, *, owner_scope: int | None
    ) -> tuple[CashFlow, ...]:
        self.get_account(account_id, owner_scope=owner_scope)
        return self._repository.list_flows(account_id)

    def link_transfer(
        self,
        *,
        owner_id: int | None,
        owner_scope: int | None,
        outflow_id: int,
        inflow_id: int,
        note: str = "",
    ) -> Transfer:
        """Link a withdrawal on one own account with a deposit on another.
        Linking is always explicit; ambiguous pairs are rejected, never
        guessed (S2.2/S2.3). v1 links same-currency flows of equal amount."""
        outflow = self._require_flow(outflow_id, owner_scope=owner_scope)
        inflow = self._require_flow(inflow_id, owner_scope=owner_scope)
        if outflow.account_id == inflow.account_id:
            raise AccountsError(
                CONTRADICTORY_VALUES, "a transfer links flows of two different accounts"
            )
        if outflow.kind != FlowKind.WITHDRAWAL or inflow.kind != FlowKind.DEPOSIT:
            raise AccountsError(
                CONTRADICTORY_VALUES,
                "a transfer links a withdrawal (outflow) with a deposit (inflow)",
            )
        if outflow.currency != inflow.currency or outflow.amount != inflow.amount:
            raise AccountsError(
                CONTRADICTORY_VALUES,
                "transfer flows must share currency and amount in v1; "
                "record a cross-currency transfer as separate external flows",
            )
        if outflow.transfer_id is not None or inflow.transfer_id is not None:
            raise AccountsError(FLOW_ALREADY_LINKED, "a flow is already linked to a transfer")
        return self._repository.insert_transfer(
            owner_id=owner_id,
            outflow_id=outflow_id,
            inflow_id=inflow_id,
            note=note,
            now=self._now(),
        )

    def list_transfers(self, *, owner_scope: int | None) -> tuple[Transfer, ...]:
        return self._repository.list_transfers(owner_scope=owner_scope)

    def cancel_transfer(
        self, transfer_id: int, *, owner_scope: int | None, confirmed: bool
    ) -> Transfer:
        transfer = self._repository.get_transfer(transfer_id)
        if transfer is None or not self._visible_owner(transfer.owner_id, owner_scope):
            raise AccountsNotFoundError(f"transfer {transfer_id} not found")
        if transfer.status == TransferStatus.CANCELLED:
            return transfer
        if not confirmed:
            raise AccountsError(
                CONFIRMATION_REQUIRED,
                f"cancelling transfer {transfer_id} requires an explicit confirmation",
            )
        cancelled = self._repository.cancel_transfer(transfer_id, now=self._now())
        if cancelled is None:  # pragma: no cover - guarded above
            raise AccountsNotFoundError(f"transfer {transfer_id} not found")
        return cancelled

    def valuation_history(
        self,
        account_id: int,
        *,
        owner_scope: int | None,
        dates: list[date],
        target_currency: str = "RUB",
    ) -> tuple[AccountValuation, ...]:
        """Recorded-value history: for each requested date the latest version
        recorded at or before that date's end is valuated; future entries never
        leak into the past. Dates are sorted and deduplicated."""
        target = _parse_currency(target_currency)
        self.get_account(account_id, owner_scope=owner_scope)
        positions = self._repository.list_positions(account_id)
        rates = self._repository.list_fx_rates(owner_scope=owner_scope)
        result: list[AccountValuation] = []
        for day in sorted(set(dates)):
            at = datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=UTC)
            versions = {
                version.position_id: version
                for version in self._repository.list_versions_up_to(
                    [p.id for p in positions], at
                )
            }
            valuations = tuple(
                valuate_position(
                    position,
                    versions[position.id],
                    target_currency=target,
                    fx_rates=rates,
                    on_date=day,
                )
                for position in positions
                if position.id in versions
            )
            valued = [v for v in valuations if v.status == ValuationStatus.OK]
            total: Decimal | None = None
            for valuation in valued:
                assert valuation.value_target is not None
                total = (
                    valuation.value_target
                    if total is None
                    else CALCULATION_CONTEXT.add(total, valuation.value_target)
                )
            result.append(
                AccountValuation(
                    account_id=account_id,
                    target_currency=target,
                    as_of=day,
                    total=total,
                    complete=len(valued) == len(valuations),
                    positions=valuations,
                )
            )
        return tuple(result)

    # ---- capital dashboard (step 5) ------------------------------------------

    def capital_dashboard(
        self,
        *,
        owner_scope: int | None,
        target_currency: str = "RUB",
        on_date: date | None = None,
    ) -> CapitalDashboard:
        """The S2.3 capital view: total with an always-visible completeness
        measure, shares by asset kind and organization, and capital movement
        from external flows only. Archived accounts are excluded from the
        total and counted in the completeness block. No value is ever
        substituted with a zero."""
        target = _parse_currency(target_currency)
        as_of = on_date or self._now().date()
        all_accounts = self._repository.list_accounts(
            owner_scope=owner_scope, include_archived=True
        )
        active = [a for a in all_accounts if a.status == AccountStatus.ACTIVE]
        archived_count = len(all_accounts) - len(active)
        valuations = tuple(
            self.valuate_account(
                account.id,
                owner_scope=owner_scope,
                target_currency=target,
                on_date=as_of,
            )
            for account in active
        )
        total: Decimal | None = None
        by_asset_kind: dict[str, Decimal] = {}
        by_organization: dict[str, Decimal] = {}
        account_totals: dict[int, Decimal] = {}
        for account, valuation in zip(active, valuations, strict=True):
            for item in valuation.positions:
                if item.value_target is None:
                    continue
                total = (
                    item.value_target
                    if total is None
                    else CALCULATION_CONTEXT.add(total, item.value_target)
                )
                account_totals[account.id] = CALCULATION_CONTEXT.add(
                    account_totals.get(account.id, Decimal(0)), item.value_target
                )
                kind_key = item.position.asset_kind.value
                by_asset_kind[kind_key] = CALCULATION_CONTEXT.add(
                    by_asset_kind.get(kind_key, Decimal(0)), item.value_target
                )
                org_key = account.organization or "—"
                by_organization[org_key] = CALCULATION_CONTEXT.add(
                    by_organization.get(org_key, Decimal(0)), item.value_target
                )
        entries = tuple(
            AccountDashboardEntry(
                account=account,
                valuation=valuation,
                share=(
                    CALCULATION_CONTEXT.divide(account_totals[account.id], total)
                    if account.id in account_totals and total
                    else None
                ),
            )
            for account, valuation in zip(active, valuations, strict=True)
        )
        connections = self._repository.list_connections(owner_scope=owner_scope)
        connected_ids = {
            c.account_id for c in connections if c.status != ConnectionStatus.REVOKED
        }
        unconnected = sum(1 for a in active if a.id not in connected_ids)
        completeness = summarize_completeness(valuations, archived_count, unconnected)
        movements = summarize_movements(
            self._repository.list_external_flows(owner_scope=owner_scope)
        )
        return CapitalDashboard(
            target_currency=target,
            as_of=as_of,
            total=total,
            complete=all(v.complete for v in valuations) and completeness.stale_prices == 0,
            accounts=entries,
            shares_by_asset_kind=compute_shares(by_asset_kind, total),
            shares_by_organization=compute_shares(by_organization, total),
            movements=movements,
            completeness=completeness,
        )

    # ---- reconciliation (step 7) ---------------------------------------------

    def check_position(
        self,
        *,
        position_id: int,
        owner_scope: int | None,
        expected: str,
        note: str = "",
        source_code: str = MANUAL_SOURCE_CODE,
    ) -> Reconciliation:
        """Compare the statement/confirmed value with the recorded one
        (S2.3). A match closes immediately; a mismatch stays visible until
        the user resolves it explicitly — never automatically."""
        position = self._require_position(position_id, owner_scope=owner_scope)
        expected_value = _parse_decimal(expected, "expected")
        if expected_value <= 0:
            raise AccountsError(
                INVALID_AMOUNT, f"expected quantity must be positive, got {expected!r}"
            )
        current = self._repository.get_current_version(position_id)
        if current is None:  # pragma: no cover - a position always has version 1
            raise AccountsNotFoundError(f"position {position_id} has no versions")
        status = (
            ReconciliationStatus.MATCH
            if current.quantity == expected_value
            else ReconciliationStatus.MISMATCH
        )
        return self._repository.insert_reconciliation(
            account_id=position.account_id,
            position_id=position_id,
            expected=expected_value,
            actual=current.quantity,
            status=status.value,
            note=note,
            source_code=source_code,
            now=self._now(),
        )

    def list_reconciliations(
        self, account_id: int, *, owner_scope: int | None
    ) -> tuple[Reconciliation, ...]:
        self.get_account(account_id, owner_scope=owner_scope)
        return self._repository.list_reconciliations(account_id)

    def resolve_reconciliation(
        self,
        reconciliation_id: int,
        *,
        owner_scope: int | None,
        resolution: str,
        confirmed: bool,
    ) -> Reconciliation:
        """Resolve a mismatch by choosing the truth version: `statement`
        applies the expected value as a correction (new version, history
        preserved); `current` keeps the recorded value. Both need an
        explicit confirmation."""
        reconciliation = self._repository.get_reconciliation(reconciliation_id)
        if reconciliation is None:
            raise AccountsNotFoundError(f"reconciliation {reconciliation_id} not found")
        account = self.get_account(reconciliation.account_id, owner_scope=owner_scope)
        if reconciliation.status != ReconciliationStatus.MISMATCH:
            return reconciliation
        resolution_value = _parse_enum(
            ReconciliationResolution, resolution, "resolution"
        )
        if not confirmed:
            raise AccountsError(
                CONFIRMATION_REQUIRED,
                f"resolving reconciliation {reconciliation_id} requires an explicit confirmation",
            )
        if resolution_value == ReconciliationResolution.STATEMENT:
            if account.status == AccountStatus.ARCHIVED:
                raise AccountsError(
                    ACCOUNT_ARCHIVED,
                    f"account {account.id} is archived; corrections are forbidden",
                )
            current = self._repository.get_current_version(reconciliation.position_id)
            if current is None:  # pragma: no cover - guarded by check_position
                raise AccountsNotFoundError(
                    f"position {reconciliation.position_id} has no versions"
                )
            self._insert_version(
                position_id=reconciliation.position_id,
                version=current.version + 1,
                supersedes_id=current.id,
                quantity=reconciliation.expected,
                price=current.price,
                price_currency=current.price_currency,
                price_as_of=current.price_as_of,
                source_code=reconciliation.source_code,
                status=current.status.value,
                note=f"reconciliation #{reconciliation_id}",
                import_id=None,
            )
        resolved = self._repository.resolve_reconciliation(
            reconciliation_id, resolution=resolution_value.value, now=self._now()
        )
        if resolved is None:  # pragma: no cover - guarded above
            raise AccountsNotFoundError(f"reconciliation {reconciliation_id} not found")
        return resolved

    # ---- internals ----------------------------------------------------------

    def _require_position(self, position_id: int, *, owner_scope: int | None) -> Position:
        position = self._repository.get_position(position_id)
        if position is None:
            raise AccountsNotFoundError(f"position {position_id} not found")
        self.get_account(position.account_id, owner_scope=owner_scope)
        return position

    def _require_import(self, import_id: int, *, owner_scope: int | None) -> ImportSession:
        session = self._repository.get_import(import_id)
        if session is None:
            raise AccountsNotFoundError(f"import {import_id} not found")
        self.get_account(session.account_id, owner_scope=owner_scope)
        return session

    def _require_flow(self, flow_id: int, *, owner_scope: int | None) -> CashFlow:
        flow = self._repository.get_flow(flow_id)
        if flow is None:
            raise AccountsNotFoundError(f"flow {flow_id} not found")
        self.get_account(flow.account_id, owner_scope=owner_scope)
        return flow

    @staticmethod
    def _visible_owner(row_owner_id: int | None, owner_scope: int | None) -> bool:
        return owner_scope is None or row_owner_id == owner_scope

    def _validate_import_row(
        self,
        values: dict[str, str],
        existing_identities: set[tuple[str, str, str]],
        seen_in_file: set[tuple[str, str, str]],
    ) -> tuple[str, str]:
        """One row -> (status, reason); duplicates are reported, never merged."""
        try:
            _parse_enum(AssetKind, values["asset_kind"], "asset_kind")
            if not values["asset_ref"]:
                raise AccountsError(FIELD_REQUIRED, "asset_ref is required")
            if not values["unit"]:
                raise AccountsError(FIELD_REQUIRED, "unit is required")
            price_as_of = None
            if values["price_as_of"]:
                try:
                    price_as_of = date.fromisoformat(values["price_as_of"])
                except ValueError as exc:
                    raise AccountsError(
                        INVALID_PERIOD, f"invalid price_as_of {values['price_as_of']!r}"
                    ) from exc
            _parse_values(
                values["quantity"],
                values["price"] or None,
                values["price_currency"] or None,
                price_as_of,
            )
        except AccountsError as exc:
            return ImportRowStatus.ERROR.value, str(exc)
        identity = (values["asset_kind"], values["asset_ref"], values["unit"])
        if identity in existing_identities or identity in seen_in_file:
            return ImportRowStatus.DUPLICATE.value, DUPLICATE_VALUE
        seen_in_file.add(identity)
        return ImportRowStatus.VALID.value, ""

    def _insert_version(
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
    ) -> PositionVersion:
        return self._repository.insert_position_version(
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
            now=self._now(),
        )
