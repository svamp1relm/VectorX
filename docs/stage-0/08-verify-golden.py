from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, getcontext
from pathlib import Path
from typing import Any

getcontext().prec = 40

D = Decimal
RATIO_FIELDS = {"nominal_return", "real_return", "net_return", "ytm", "gross_mean", "net_mean"}


def decimal_value(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise TypeError(f"Decimal value required, got {value!r}")
    return D(str(value))


def result(status: str, values: dict[str, Any], reason: str | None = None, field: str | None = None):
    return {"status": status, "reason": reason, "field": field, "values": values}


def verify_core(inputs: dict[str, Any]):
    nominal = decimal_value(inputs["net_money_result"]) / decimal_value(inputs["invested_capital"])
    inflation = inputs["inflation_rate"]
    if inflation is None:
        return result("unavailable", {"nominal_return": nominal, "real_return": None}, "INFLATION_UNKNOWN")
    real = (1 + nominal) / (1 + decimal_value(inflation)) - 1
    return result("ok", {"nominal_return": nominal, "real_return": real})


def verify_deposit_simple(inputs: dict[str, Any]):
    principal = decimal_value(inputs["principal"])
    interest = (
        principal
        * decimal_value(inputs["annual_rate"])
        * D(inputs["actual_days"])
        / D(inputs["year_basis"])
    )
    values = {"gross_interest": interest, "gross_ending": principal + interest}
    tax = inputs["tax_amount"]
    if tax is None:
        values.update({"net_result": None, "net_ending": None, "net_return": None})
        return result("unavailable", values, "TAX_UNKNOWN")
    net = interest - decimal_value(inputs["fee_amount"]) - decimal_value(tax)
    values.update({"net_result": net, "net_ending": principal + net, "net_return": net / principal})
    return result("ok", values)


def verify_deposit_capitalization(inputs: dict[str, Any]):
    balance = decimal_value(inputs["principal"])
    rate = (
        decimal_value(inputs["annual_rate"])
        * D(inputs["period_days"])
        / D(inputs["year_basis"])
    )
    for _ in range(inputs["periods"]):
        balance += balance * rate
    balance -= decimal_value(inputs["fees"])
    return result(
        "ok",
        {"ending_balance": balance, "gross_interest": balance - decimal_value(inputs["principal"])},
    )


def required_field(name: str):
    return result("error", {}, "FIELD_REQUIRED", name)


def xnpv(rate: Decimal, purchase_date: date, flows: list[tuple[date, Decimal]]) -> Decimal:
    return sum(
        (
            value
            / (1 + rate) ** (D((flow_date - purchase_date).days) / D("365.25"))
            for flow_date, value in flows
        ),
        D(0),
    )


def solve_ytm(purchase_date: date, flows: list[tuple[date, Decimal]]) -> Decimal:
    low = D("-0.999999999999999999999999999999")
    high = D("10")
    if xnpv(low, purchase_date, flows) * xnpv(high, purchase_date, flows) > 0:
        raise ValueError("NO_UNIQUE_YTM")
    for _ in range(300):
        middle = (low + high) / 2
        if xnpv(middle, purchase_date, flows) > 0:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def verify_ofz(inputs: dict[str, Any]):
    if inputs.get("accrued_per_unit") is None:
        return required_field("accrued_per_unit")
    quantity = decimal_value(inputs["quantity"])
    clean = quantity * decimal_value(inputs["face_value"]) * decimal_value(inputs["clean_price_fraction"])
    accrued = quantity * decimal_value(inputs["accrued_per_unit"])
    purchase_fee = decimal_value(inputs["purchase_fee"])
    initial = clean + accrued + purchase_fee
    coupon_total = D(len(inputs["coupon_dates"])) * quantity * decimal_value(inputs["coupon_per_unit"])
    redemption = decimal_value(inputs["redemption_amount"])
    future = coupon_total + redemption
    values = {
        "initial_outflow": initial,
        "future_inflows": future,
        "gross_result": future - initial + purchase_fee,
    }
    tax = inputs["tax_amount"]
    if tax is None:
        values.update({"net_result": None, "net_return": None})
        return result("unavailable", values, "TAX_UNKNOWN")
    net = future - initial - decimal_value(tax)
    net_return = net / initial
    values.update({"net_result": net, "net_return": net_return})
    inflation = inputs["inflation_rate"]
    real = None if inflation is None else (1 + net_return) / (1 + decimal_value(inflation)) - 1
    values["real_return"] = real
    purchase_date = date.fromisoformat(inputs["purchase_date"])
    coupon_dates = [date.fromisoformat(value) for value in inputs["coupon_dates"]]
    redemption_date = date.fromisoformat(inputs.get("redemption_date", inputs["coupon_dates"][-1] if coupon_dates else None))
    flows = [(purchase_date, -initial)]
    coupon_per_date = quantity * decimal_value(inputs["coupon_per_unit"])
    flows.extend((coupon_date, coupon_per_date) for coupon_date in coupon_dates)
    flows.append((redemption_date, redemption))
    values["ytm"] = solve_ytm(purchase_date, flows)
    return result("ok", values)


def verify_metal(inputs: dict[str, Any]):
    quantity = decimal_value(inputs["quantity"])
    buy = quantity * decimal_value(inputs["buy_ask"])
    sell = quantity * decimal_value(inputs["sell_bid"])
    buy_fee = decimal_value(inputs["buy_fee"])
    sell_fee = decimal_value(inputs["sell_fee"])
    values = {
        "buy_notional": buy,
        "sell_notional": sell,
        "gross_price_result": sell - buy,
        "invested_capital": buy + buy_fee,
    }
    tax = inputs["tax_amount"]
    if tax is None:
        values.update({"net_result": None, "net_return": None})
        return result("unavailable", values, "TAX_UNKNOWN")
    net = sell - sell_fee - buy - buy_fee - decimal_value(tax)
    values.update({"net_result": net, "net_return": net / values["invested_capital"]})
    return result("ok", values)


def verify_research(inputs: dict[str, Any]):
    gross = inputs["gross_r"]
    commission = inputs["commission_r"]
    slippage = inputs["slippage_r"]
    if not len(gross) == len(commission) == len(slippage):
        raise ValueError("Cost arrays must have the same length")
    if any(value is None for value in commission):
        return result("error", {}, "COST_BASIS_REQUIRED", "commission_r")
    if any(value is None for value in slippage):
        return result("error", {}, "COST_BASIS_REQUIRED", "slippage_r")
    net = [
        decimal_value(gross_value) - decimal_value(commission_value) - decimal_value(slippage_value)
        for gross_value, commission_value, slippage_value in zip(gross, commission, slippage, strict=True)
    ]
    if not gross:
        return result(
            "ok",
            {"net_r": [], "trades": 0, "total_return": D(0), "gross_mean": None, "net_mean": None},
        )
    gross_values = [decimal_value(value) for value in gross]
    return result(
        "ok",
        {
            "net_r": net,
            "gross_mean": sum(gross_values) / D(len(gross_values)),
            "net_mean": sum(net) / D(len(net)),
        },
    )


def calculate(case: dict[str, Any]):
    method = case["method_id"]
    inputs = case["inputs"]
    if method == "MTH-CORE-001":
        return verify_core(inputs)
    if method == "MTH-DEP-001":
        return verify_deposit_simple(inputs)
    if method == "MTH-DEP-002":
        return verify_deposit_capitalization(inputs)
    if method == "MTH-DEP-003":
        if inputs.get("early_redemption_amount") is None:
            return required_field("early_redemption_amount")
        raise ValueError("Numeric early redemption example requires cash flows")
    if method == "MTH-OFZ-001":
        return verify_ofz(inputs)
    if method == "MTH-OFZ-002":
        if inputs.get("scenario_clean_price_fraction") is None:
            return required_field("scenario_clean_price_fraction")
        raise ValueError("Numeric early sale example requires full cash flows")
    if method == "MTH-MET-001":
        return verify_metal(inputs)
    if method == "MTH-RES-001":
        return verify_research(inputs)
    raise ValueError(f"Unknown method {method}")


def assert_value(case_id: str, field: str, expected: Any, actual: Any, tolerance: Decimal):
    if expected is None or actual is None:
        if expected is not actual:
            raise AssertionError(f"{case_id}.{field}: expected {expected!r}, got {actual!r}")
        return
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            raise AssertionError(f"{case_id}.{field}: list mismatch")
        for index, (expected_item, actual_item) in enumerate(zip(expected, actual, strict=True)):
            assert_value(case_id, f"{field}[{index}]", expected_item, actual_item, tolerance)
        return
    if isinstance(expected, int) and not isinstance(expected, bool):
        if actual != expected:
            raise AssertionError(f"{case_id}.{field}: expected {expected}, got {actual}")
        return
    if abs(decimal_value(expected) - actual) > tolerance:
        raise AssertionError(f"{case_id}.{field}: expected {expected}, got {actual}")


def verify_case(case: dict[str, Any], document: dict[str, Any]):
    actual = calculate(case)
    expected = case["expected"]
    if actual["status"] != expected["status"]:
        raise AssertionError(f"{case['case_id']}: status {actual['status']} != {expected['status']}")
    if actual["reason"] != expected.get("reason") or actual["field"] != expected.get("field"):
        raise AssertionError(f"{case['case_id']}: reason/field mismatch")
    expected_values = expected["values"]
    if set(actual["values"]) != set(expected_values):
        raise AssertionError(f"{case['case_id']}: value keys mismatch")
    for field, expected_value in expected_values.items():
        if field in RATIO_FIELDS:
            tolerance = D(expected.get("ratio_tolerance", document["default_ratio_tolerance"]))
        else:
            tolerance = D(expected.get("money_tolerance", document["default_money_tolerance"]))
        assert_value(case["case_id"], field, expected_value, actual["values"][field], tolerance)


def main():
    path = Path(__file__).with_name("04-golden-cases.json")
    document = json.loads(path.read_text(encoding="utf-8"))
    if document["format_version"] != "1.0.0" or document["synthetic_inputs"] is not True:
        raise ValueError("Unsupported or non-synthetic golden document")
    cases = document["cases"]
    ids = [case["case_id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate case_id")
    for case in cases:
        if case["kind"] not in {"normal", "boundary", "unavailable", "error"}:
            raise ValueError(f"Invalid kind in {case['case_id']}")
        verify_case(case, document)
        print(f"PASS {case['case_id']} {case['expected']['status']}")
    print(f"Verified {len(cases)} golden cases with Decimal precision {getcontext().prec}")


if __name__ == "__main__":
    main()
