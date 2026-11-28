"""Price shock stress test for lending positions."""

from dataclasses import dataclass

from ohlcv_lab.aave import (
    Position,
    Reserve,
    collateral_value,
    debt_value,
    health_factor,
)
from ohlcv_lab.exceptions import InvalidRiskInputError


@dataclass(frozen=True)
class StressResult:
    """What a price shock does to a set of positions."""

    drop: float
    positions: int
    liquidatable: int
    debt_usd: float
    liquidatable_debt_usd: float
    bad_debt_usd: float

    @property
    def liquidatable_share(self) -> float:
        return self.liquidatable / self.positions if self.positions else 0.0


def shocked_prices(
    reserves: dict[str, Reserve], symbols: list[str], drop: float
) -> dict[str, float]:
    """Prices of `symbols` after a fall of `drop`, so 0.3 means minus 30 %."""
    if not 0 <= drop < 1:
        raise InvalidRiskInputError(f"drop must be in [0, 1), got {drop}")
    prices = {}
    for symbol in symbols:
        if symbol not in reserves:
            raise InvalidRiskInputError(f"no reserve for symbol {symbol!r}")
        prices[symbol] = reserves[symbol].price_usd * (1 - drop)
    return prices


def stress_test(
    positions: list[Position],
    reserves: dict[str, Reserve],
    symbols: list[str],
    drop: float,
) -> StressResult:
    """Cut the price of `symbols` by `drop` and count the positions that can be liquidated.

    Bad debt is debt that the collateral no longer covers at all, even
    before any liquidation bonus. Closing only part of a position at a time
    (the close factor) is not modelled: a liquidatable position counts in full.
    """
    prices = shocked_prices(reserves, symbols, drop)
    liquidatable = 0
    total_debt = 0.0
    liquidatable_debt = 0.0
    bad_debt = 0.0
    for position in positions:
        debt = debt_value(position, reserves, prices)
        total_debt += debt
        if health_factor(position, reserves, prices) < 1:
            liquidatable += 1
            liquidatable_debt += debt
            bad_debt += max(0.0, debt - collateral_value(position, reserves, prices))
    return StressResult(
        drop=drop,
        positions=len(positions),
        liquidatable=liquidatable,
        debt_usd=total_debt,
        liquidatable_debt_usd=liquidatable_debt,
        bad_debt_usd=bad_debt,
    )


def stress_curve(
    positions: list[Position],
    reserves: dict[str, Reserve],
    symbols: list[str],
    drops: list[float],
) -> list[StressResult]:
    """Run stress_test for each drop in `drops`."""
    return [stress_test(positions, reserves, symbols, drop) for drop in drops]
