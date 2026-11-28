import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from ohlcv_lab.subgraph import (
    URL_ENV_VAR,
    SubgraphError,
    fetch_positions,
    fetch_reserves,
    parse_positions,
    parse_reserve,
    parse_reserves,
    run_query,
)

SAMPLE = json.loads((Path(__file__).parent.parent / "examples" / "aave_sample.json").read_text())

RAW_WETH = {
    "symbol": "WETH",
    "decimals": 18,
    "price": {"priceInEth": "300000000000"},
    "totalATokenSupply": str(1000 * 10**18),
    "totalCurrentVariableDebt": str(400 * 10**18),
    "baseLTVasCollateral": "8050",
    "reserveLiquidationThreshold": "8300",
    "reserveFactor": "1500",
    "optimalUtilisationRate": str(8 * 10**26),
    "baseVariableBorrowRate": "0",
    "variableRateSlope1": str(27 * 10**24),
    "variableRateSlope2": str(8 * 10**26),
}


def _session_returning(body):
    session = MagicMock()
    response = MagicMock()
    response.json.return_value = body
    session.post.return_value = response
    return session


def test_parse_reserve_scales_units():
    reserve = parse_reserve(RAW_WETH)

    assert reserve.symbol == "WETH"
    assert reserve.price_usd == 3000.0
    assert reserve.total_supplied == 1000.0
    assert reserve.total_borrowed == 400.0
    assert reserve.ltv == 0.805
    assert reserve.liquidation_threshold == 0.83
    assert reserve.rate_model.optimal_utilization == pytest.approx(0.8)
    assert reserve.rate_model.slope1 == pytest.approx(0.027)
    assert reserve.rate_model.reserve_factor == 0.15


def test_parse_reserves_is_keyed_by_symbol():
    assert list(parse_reserves([RAW_WETH])) == ["WETH"]


def _user(entries):
    return {"id": "0xabc", "reserves": entries}


def _entry(symbol, decimals, supplied, borrowed, enabled):
    return {
        "currentATokenBalance": str(supplied),
        "currentVariableDebt": str(borrowed),
        "usageAsCollateralEnabledOnUser": enabled,
        "reserve": {"symbol": symbol, "decimals": decimals},
    }


def test_parse_positions_splits_collateral_and_debt():
    user = _user([
        _entry("WETH", 18, 5 * 10**18, 0, True),
        _entry("USDC", 6, 0, 4_000 * 10**6, False),
    ])

    (position,) = parse_positions([user])

    assert position.user == "0xabc"
    assert position.collateral == {"WETH": 5.0}
    assert position.debt == {"USDC": 4000.0}


def test_parse_positions_ignores_supply_not_used_as_collateral():
    user = _user([
        _entry("WETH", 18, 5 * 10**18, 0, False),
        _entry("USDC", 6, 0, 100 * 10**6, False),
    ])

    (position,) = parse_positions([user])

    assert position.collateral == {}


def test_parse_positions_drops_users_without_debt():
    user = _user([_entry("WETH", 18, 5 * 10**18, 0, True)])

    assert parse_positions([user]) == []


def test_run_query_returns_data_and_posts_the_query():
    session = _session_returning({"data": {"reserves": []}})

    data = run_query("query {}", {"a": 1}, url="http://x", session=session)

    assert data == {"reserves": []}
    args, kwargs = session.post.call_args
    assert args[0] == "http://x"
    assert kwargs["json"] == {"query": "query {}", "variables": {"a": 1}}


def test_run_query_raises_on_graphql_errors():
    session = _session_returning({"errors": [{"message": "bad"}]})

    with pytest.raises(SubgraphError):
        run_query("query {}", url="http://x", session=session)


def test_run_query_without_url_asks_for_the_env_variable(monkeypatch):
    monkeypatch.delenv(URL_ENV_VAR, raising=False)

    with pytest.raises(SubgraphError, match=URL_ENV_VAR):
        run_query("query {}", session=MagicMock())


def test_fetch_reserves_parses_the_answer():
    session = _session_returning({"data": {"reserves": [RAW_WETH]}})

    reserves = fetch_reserves(url="http://x", session=session)

    assert reserves["WETH"].price_usd == 3000.0


def test_fetch_positions_pages_until_a_short_page():
    users = SAMPLE["users"]
    session = MagicMock()
    responses = []
    for page in (users[:100], users[100:150]):
        response = MagicMock()
        response.json.return_value = {"data": {"users": page}}
        responses.append(response)
    session.post.side_effect = responses

    positions = fetch_positions(max_users=500, url="http://x", session=session)

    assert len(positions) == 150
    assert session.post.call_count == 2
    assert session.post.call_args_list[1].kwargs["json"]["variables"] == {"first": 100, "skip": 100}


def test_fetch_positions_stops_at_max_users():
    users = SAMPLE["users"]
    session = _session_returning({"data": {"users": users[:30]}})

    positions = fetch_positions(max_users=30, url="http://x", session=session)

    assert len(positions) == 30
    assert session.post.call_count == 1


def test_sample_file_parses():
    reserves = parse_reserves(SAMPLE["reserves"])
    positions = parse_positions(SAMPLE["users"])

    assert set(reserves) == {"WETH", "wstETH", "WBTC", "USDC", "USDT", "DAI"}
    assert len(positions) == 400
