"""Read Aave v3 reserves and borrower positions from a subgraph.

The endpoint URL comes from the AAVE_SUBGRAPH_URL environment variable.
The Graph's hosted endpoints need an API key, which is part of that URL.
Only reads, nothing here signs or sends a transaction.
"""

import os
from collections import defaultdict

import requests

from ohlcv_lab.aave import Position, RateModel, Reserve
from ohlcv_lab.exceptions import OhlcvLabError
from ohlcv_lab.http_client import DEFAULT_TIMEOUT, build_session

URL_ENV_VAR = "AAVE_SUBGRAPH_URL"

RAY = 10**27
BPS = 10**4
# the v3 oracle quotes prices in USD with 8 decimals
PRICE_DECIMALS = 8

PAGE_SIZE = 100

RESERVES_QUERY = """
query Reserves {
  reserves(first: 100, where: {isActive: true}) {
    symbol
    decimals
    price { priceInEth }
    totalATokenSupply
    totalCurrentVariableDebt
    baseLTVasCollateral
    reserveLiquidationThreshold
    reserveFactor
    optimalUtilisationRate
    baseVariableBorrowRate
    variableRateSlope1
    variableRateSlope2
  }
}
"""

BORROWERS_QUERY = """
query Borrowers($first: Int!, $skip: Int!) {
  users(first: $first, skip: $skip, where: {borrowedReservesCount_gt: 0}) {
    id
    reserves {
      currentATokenBalance
      currentVariableDebt
      usageAsCollateralEnabledOnUser
      reserve { symbol decimals }
    }
  }
}
"""


class SubgraphError(OhlcvLabError):
    """Raised when the subgraph is not configured or answers with an error."""


def subgraph_url() -> str:
    url = os.environ.get(URL_ENV_VAR)
    if not url:
        raise SubgraphError(f"set {URL_ENV_VAR} to an Aave v3 subgraph URL")
    return url


def run_query(
    query: str,
    variables: dict | None = None,
    url: str | None = None,
    session: requests.Session | None = None,
) -> dict:
    """POST a GraphQL query and return the `data` part of the answer."""
    session = session or build_session()
    response = session.post(
        url or subgraph_url(),
        json={"query": query, "variables": variables or {}},
        timeout=DEFAULT_TIMEOUT,
    )
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        raise SubgraphError(f"subgraph returned errors: {body['errors']}")
    return body["data"]


def parse_reserve(raw: dict) -> Reserve:
    """Turn one subgraph reserve into a Reserve. Token amounts are scaled by decimals."""
    scale = 10 ** int(raw["decimals"])
    model = RateModel(
        base_rate=int(raw["baseVariableBorrowRate"]) / RAY,
        slope1=int(raw["variableRateSlope1"]) / RAY,
        slope2=int(raw["variableRateSlope2"]) / RAY,
        optimal_utilization=int(raw["optimalUtilisationRate"]) / RAY,
        reserve_factor=int(raw["reserveFactor"]) / BPS,
    )
    return Reserve(
        symbol=raw["symbol"],
        price_usd=int(raw["price"]["priceInEth"]) / 10**PRICE_DECIMALS,
        total_supplied=int(raw["totalATokenSupply"]) / scale,
        total_borrowed=int(raw["totalCurrentVariableDebt"]) / scale,
        ltv=int(raw["baseLTVasCollateral"]) / BPS,
        liquidation_threshold=int(raw["reserveLiquidationThreshold"]) / BPS,
        rate_model=model,
    )


def parse_reserves(raw_reserves: list[dict]) -> dict[str, Reserve]:
    """Parse reserves into a dict keyed by symbol."""
    reserves = {}
    for raw in raw_reserves:
        reserve = parse_reserve(raw)
        reserves[reserve.symbol] = reserve
    return reserves


def parse_positions(raw_users: list[dict]) -> list[Position]:
    """Turn subgraph users into positions, dropping users that end up with no debt."""
    positions = []
    for user in raw_users:
        collateral: dict[str, float] = defaultdict(float)
        debt: dict[str, float] = defaultdict(float)
        for entry in user["reserves"]:
            symbol = entry["reserve"]["symbol"]
            scale = 10 ** int(entry["reserve"]["decimals"])
            borrowed = int(entry["currentVariableDebt"]) / scale
            supplied = int(entry["currentATokenBalance"]) / scale
            if borrowed > 0:
                debt[symbol] += borrowed
            if supplied > 0 and entry["usageAsCollateralEnabledOnUser"]:
                collateral[symbol] += supplied
        if debt:
            positions.append(Position(user["id"], dict(collateral), dict(debt)))
    return positions


def fetch_reserves(
    url: str | None = None, session: requests.Session | None = None
) -> dict[str, Reserve]:
    data = run_query(RESERVES_QUERY, url=url, session=session)
    return parse_reserves(data["reserves"])


def fetch_positions(
    max_users: int = 500,
    url: str | None = None,
    session: requests.Session | None = None,
) -> list[Position]:
    """Fetch up to `max_users` borrowers. This is a sample of the market, not all of it."""
    raw_users: list[dict] = []
    while len(raw_users) < max_users:
        size = min(PAGE_SIZE, max_users - len(raw_users))
        data = run_query(
            BORROWERS_QUERY,
            {"first": size, "skip": len(raw_users)},
            url=url,
            session=session,
        )
        page = data["users"]
        raw_users.extend(page)
        if len(page) < size:
            break
    return parse_positions(raw_users)
