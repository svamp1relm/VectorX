"""Reference portfolio fixture (stage 4, step 8).

A reproducible golden portfolio: several accounts, currencies, asset kinds,
an internal transfer, stale and draft positions. The expected statement
(`STATEMENT`) is the external truth every reconciliation must match; all
expected aggregates are derived once and frozen here, so any numeric drift
in the accounts contour fails loudly.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from vectorx.accounts.repository import AccountsRepository
from vectorx.accounts.service import AccountsService

DAY1 = datetime(2026, 1, 19, 12, 0, tzinfo=UTC)
DAY2 = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)
AS_OF = date(2026, 1, 20)

EXPECTED_ACCOUNT_TOTALS = {
    "ИИС": Decimal(8000),  # 12 DEMO x 250 + 5000 RUB (после корректировки)
    "Кошелёк": Decimal(9000),  # 100 USD x 90
    "Вклад": Decimal(50000),  # устаревшая цена — входит в итог, помечена stale
}
EXPECTED_TOTAL = Decimal(67000)
EXPECTED_SHARES_BY_KIND = {
    "security": Decimal(3000),
    "currency": Decimal(14000),
    "deposit": Decimal(50000),
}
# внутренний перевод 1000 RUB (ИИС -> Вклад) в движение капитала не входит
EXPECTED_MOVEMENTS = {
    "RUB": (Decimal(5000), Decimal(0), Decimal(5000)),
    "USD": (Decimal(0), Decimal(200), Decimal(-200)),
}
EXPECTED_COMPLETENESS = {
    "positions_total": 5,
    "positions_valued": 4,
    "price_unknown": 0,
    "fx_unknown": 0,
    "drafts": 1,
    "unsupported": 0,
    "stale_prices": 1,
}
EXPECTED_HISTORY_DAY1 = {"ИИС": Decimal(7500)}  # до корректировки 10 -> 12

# Эталонная выписка: (счёт, asset_ref, unit, количество) — всё сходится.
STATEMENT = (
    ("ИИС", "DEMO", "piece", "12"),
    ("ИИС", "RUB", "currency", "5000"),
    ("Кошелёк", "USD", "currency", "100"),
    ("Вклад", "Вклад-001", "currency", "50000"),
)


def build_reference_portfolio(repository: AccountsRepository) -> dict[str, int]:
    """Build the portfolio through the service API (no direct writes);
    returns account ids by name. Initial entries are recorded on DAY1, the
    correction on DAY2 — so the recorded-value history differs by date."""
    day1 = AccountsService(repository, now=lambda: DAY1)
    day2 = AccountsService(repository, now=lambda: DAY2)
    ids: dict[str, int] = {}
    for name, organization, kind, currency in (
        ("ИИС", "Брокер А", "brokerage", "RUB"),
        ("Кошелёк", "Банк Б", "cash", "USD"),
        ("Вклад", "Банк В", "deposit", "RUB"),
    ):
        account = day1.create_account(
            owner_id=None, organization=organization, kind=kind, name=name, currency=currency
        )
        ids[name] = account.id

    demo = day1.add_position(
        account_id=ids["ИИС"], owner_scope=None, asset_kind="security",
        asset_ref="DEMO", unit="piece", quantity="10",
        price="250", price_currency="RUB", price_as_of=date(2026, 1, 15),
    )
    day1.add_position(
        account_id=ids["ИИС"], owner_scope=None, asset_kind="currency",
        asset_ref="RUB", unit="currency", quantity="5000",
        price="1", price_currency="RUB", price_as_of=date(2026, 1, 15),
    )
    day1.add_position(
        account_id=ids["Кошелёк"], owner_scope=None, asset_kind="currency",
        asset_ref="USD", unit="currency", quantity="100",
        price="1", price_currency="USD", price_as_of=date(2026, 1, 15),
    )
    day1.add_position(
        account_id=ids["Вклад"], owner_scope=None, asset_kind="deposit",
        asset_ref="Вклад-001", unit="currency", quantity="50000",
        price="1", price_currency="RUB", price_as_of=date(2025, 11, 1),  # устаревшая
    )
    day1.add_position(
        account_id=ids["Вклад"], owner_scope=None, asset_kind="currency",
        asset_ref="EUR", unit="currency", quantity="40", status="draft",
    )
    day2.correct_position(
        position_id=demo.position.id, owner_scope=None, quantity="12",
        price="250", price_currency="RUB", price_as_of=date(2026, 1, 20),
        note="сверка с брокером",
    )
    day1.add_fx_rate(
        owner_id=None, base_currency="USD", quote_currency="RUB",
        rate="90", as_of=date(2026, 1, 19),
    )
    day1.add_flow(
        account_id=ids["ИИС"], owner_scope=None, kind="deposit",
        amount="5000", currency="RUB", occurred_on=date(2026, 1, 10),
    )
    outflow = day1.add_flow(
        account_id=ids["ИИС"], owner_scope=None, kind="withdrawal",
        amount="1000", currency="RUB", occurred_on=date(2026, 1, 12),
    )
    inflow = day1.add_flow(
        account_id=ids["Вклад"], owner_scope=None, kind="deposit",
        amount="1000", currency="RUB", occurred_on=date(2026, 1, 12),
    )
    day1.link_transfer(
        owner_id=None, owner_scope=None, outflow_id=outflow.id, inflow_id=inflow.id,
        note="пополнение вклада",
    )
    day1.add_flow(
        account_id=ids["Кошелёк"], owner_scope=None, kind="withdrawal",
        amount="200", currency="USD", occurred_on=date(2026, 1, 14),
    )
    return ids
