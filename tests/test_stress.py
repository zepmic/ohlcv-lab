import pytest

from ohlcv_lab.aave import Position, RateModel, Reserve
from ohlcv_lab.exceptions import InvalidRiskInputError
from ohlcv_lab.stress import shocked_prices, stress_curve, stress_test

MODEL = RateModel(0.0, 0.04, 0.6, 0.8, 0.1)


def _reserves():
    return {
        "WETH": Reserve("WETH", 2000.0, 1000.0, 500.0, 0.80, 0.80, MODEL),
        "USDC": Reserve("USDC", 1.0, 5_000_000.0, 4_000_000.0, 0.75, 0.78, MODEL),
    }


def _positions():
    # collateral 20000 usd, threshold 0.8, so HF = 16000 / debt
    safe = Position("safe", {"WETH": 10.0}, {"USDC": 8000.0})        # HF 2.0, liquidated below -60 %
    medium = Position("medium", {"WETH": 10.0}, {"USDC": 12_000.0})  # HF 1.33, liquidated below -25 %
    risky = Position("risky", {"WETH": 10.0}, {"USDC": 15_000.0})    # HF 1.07, liquidated below -6.3 %
    return [safe, medium, risky]


def test_shocked_prices_cut_only_the_given_symbols():
    prices = shocked_prices(_reserves(), ["WETH"], 0.3)

    assert prices == {"WETH": pytest.approx(1400.0)}


def test_shocked_prices_reject_unknown_symbol_and_bad_drop():
    with pytest.raises(InvalidRiskInputError):
        shocked_prices(_reserves(), ["DOGE"], 0.3)
    with pytest.raises(InvalidRiskInputError):
        shocked_prices(_reserves(), ["WETH"], 1.0)


def test_no_drop_liquidates_nobody_here():
    result = stress_test(_positions(), _reserves(), ["WETH"], 0.0)

    assert result.liquidatable == 0
    assert result.positions == 3
    assert result.debt_usd == 35_000.0


def test_thirty_percent_drop_liquidates_the_medium_and_risky_position():
    result = stress_test(_positions(), _reserves(), ["WETH"], 0.30)

    assert result.liquidatable == 2
    assert result.liquidatable_debt_usd == 27_000.0
    assert result.liquidatable_share == pytest.approx(2 / 3)


def test_bad_debt_only_when_collateral_is_below_debt():
    # at -30 % the collateral is worth 14000, the risky debt is 15000
    result = stress_test(_positions(), _reserves(), ["WETH"], 0.30)

    assert result.bad_debt_usd == pytest.approx(1000.0)


def test_stablecoin_only_shock_does_not_move_weth_positions():
    result = stress_test(_positions(), _reserves(), [], 0.30)

    assert result.liquidatable == 0


def test_stress_curve_is_monotone_in_the_drop():
    results = stress_curve(_positions(), _reserves(), ["WETH"], [0.0, 0.1, 0.3, 0.7])

    counts = [r.liquidatable for r in results]
    assert counts == sorted(counts)
    assert counts == [0, 1, 2, 3]


def test_empty_position_list():
    result = stress_test([], _reserves(), ["WETH"], 0.3)

    assert result.liquidatable == 0
    assert result.liquidatable_share == 0.0
