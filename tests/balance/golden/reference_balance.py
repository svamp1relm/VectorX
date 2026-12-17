"""Reference target-balance fixture (stage 5, step 7).

A reproducible golden scenario: one brokerage account with two positions
(cash and metal), a two-class rule version (protective 0.5 / growth 0.5,
tolerance 3 p.p.) and a portfolio that breaches both tolerances
(0.7 / 0.3). Every expected number — shares, deviations, signal payload,
what-if outcome and expenses — is derived once and frozen here, so any
numeric drift in the balance contour fails loudly. Everything is built
through the public service APIs; there are no direct writes.
"""

from datetime import date
from decimal import Decimal

from vectorx.accounts.service import AccountsService
from vectorx.balance.repository import ClassTargetInput
from vectorx.balance.service import BalanceService
from vectorx.balance.whatif import OperationKind, WhatIfInputs, WhatIfOperation

AS_OF = date(2026, 2, 10)
PRICE_AS_OF = date(2026, 2, 1)
TARGET_CURRENCY = "RUB"

PROTECTIVE = "protective"
GROWTH = "growth"
TARGET_SHARE = Decimal("0.5")
TOLERANCE_PP = Decimal(3)

CASH_QUANTITY = "700"
METAL_QUANTITY = "2"
METAL_PRICE = "150"

EXPECTED_TOTAL = Decimal("1000.000000000000000000")
EXPECTED_CLASSES = {
    PROTECTIVE: {
        "value": Decimal("700.000000000000000000"),
        "share": Decimal("0.7"),
        "deviation_pp": Decimal(20),
        "breached": True,
    },
    GROWTH: {
        "value": Decimal("300.000000000000000000"),
        "share": Decimal("0.3"),
        "deviation_pp": Decimal(-20),
        "breached": True,
    },
}
# snapshot.classes are sorted by class name — growth first.
EXPECTED_SIGNAL_CLASSES = (GROWTH, PROTECTIVE)
EXPECTED_SIGNAL_REVISION = 1

# What-if variant: sell 200 of protective, buy 200 of growth — the portfolio
# returns to the 0.5/0.5 target with zero external cash. Commission and
# spread are confirmed inputs; the taxable base is not confirmed, so the tax
# is TAX_UNKNOWN and the expense total stays unknown (UX-S3-02).
WHATIF_OPERATIONS = (
    WhatIfOperation(kind=OperationKind.SELL, class_name=PROTECTIVE, amount=Decimal(200)),
    WhatIfOperation(kind=OperationKind.BUY, class_name=GROWTH, amount=Decimal(200)),
)
WHATIF_INPUTS = WhatIfInputs(
    available_cash=Decimal(0),
    fee=Decimal(10),
    spread=Decimal(5),
    taxable_income=None,
    early_close_penalty=None,
)
EXPECTED_CASH_NEEDED = Decimal(0)
EXPECTED_FEE = Decimal(10)
EXPECTED_SPREAD = Decimal(5)
EXPECTED_TOTAL_AFTER = Decimal("1000.000000000000000000")
EXPECTED_CLASS_AFTER = {
    "value": Decimal("500.000000000000000000"),
    "share": Decimal("0.5"),
    "deviation_pp": Decimal(0),
    "breached": False,
}

PLAN_NAME = "Возврат к цели"


def build_reference_balance(
    balance: BalanceService, accounts: AccountsService
) -> dict[str, int]:
    """Build the scenario through the service APIs; returns the config and
    account ids. The portfolio is 700 RUB cash (protective) and 2 g of
    metal at 150 RUB (growth) — a 0.7/0.3 split against the 0.5/0.5 target."""
    account = accounts.create_account(
        owner_id=None,
        organization="Брокер А",
        kind="brokerage",
        name="ИИС",
        currency=TARGET_CURRENCY,
    )
    cash = accounts.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="currency",
        asset_ref="RUB",
        unit="currency",
        quantity=CASH_QUANTITY,
        price="1",
        price_currency=TARGET_CURRENCY,
        price_as_of=PRICE_AS_OF,
    )
    metal = accounts.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="metal",
        asset_ref="XAU",
        unit="gram",
        quantity=METAL_QUANTITY,
        price=METAL_PRICE,
        price_currency=TARGET_CURRENCY,
        price_as_of=PRICE_AS_OF,
    )
    config = balance.create_config(owner_id=None, name="Эталонный баланс")
    balance.set_scope(config.id, owner_scope=None, account_ids=[account.id])
    balance.set_classification(
        config_id=config.id,
        owner_scope=None,
        mappings=[(cash.position.id, PROTECTIVE), (metal.position.id, GROWTH)],
    )
    version = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=[
            ClassTargetInput(
                class_name=PROTECTIVE,
                target_share=TARGET_SHARE,
                tolerance_pp=TOLERANCE_PP,
            ),
            ClassTargetInput(
                class_name=GROWTH,
                target_share=TARGET_SHARE,
                tolerance_pp=TOLERANCE_PP,
            ),
        ],
    )
    balance.activate(config.id, version.id, owner_scope=None, confirmed=True)
    return {"config_id": config.id, "account_id": account.id, "version_id": version.id}
