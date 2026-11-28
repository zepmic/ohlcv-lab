"""Write examples/aave_sample.json: made up borrowers on top of Aave v3 style reserves.

The reserve parameters are close to the Aave v3 Ethereum market but not exact
and the prices are fixed numbers. The borrowers are random, with a fixed seed.
The file has the same shape as the subgraph answers parsed in ohlcv_lab.subgraph,
so the notebook runs without an API key.
"""

import json
import random
from pathlib import Path

RAY = 10**27
BPS = 10**4

# symbol, decimals, price usd, supplied, borrowed, ltv, threshold, reserve factor,
# base rate, slope1, slope2, optimal utilization
RESERVES = [
    ("WETH", 18, 3000.0, 2_100_000, 1_150_000, 0.805, 0.83, 0.15, 0.0, 0.027, 0.80, 0.80),
    ("wstETH", 18, 3550.0, 1_400_000, 12_000, 0.785, 0.81, 0.15, 0.0, 0.045, 0.80, 0.45),
    ("WBTC", 8, 95000.0, 38_000, 4_000, 0.73, 0.78, 0.50, 0.0, 0.04, 3.00, 0.45),
    ("USDC", 6, 1.0, 4_300_000_000, 3_700_000_000, 0.75, 0.78, 0.10, 0.0, 0.04, 0.60, 0.92),
    ("USDT", 6, 1.0, 2_900_000_000, 2_400_000_000, 0.75, 0.78, 0.10, 0.0, 0.04, 0.60, 0.92),
    ("DAI", 18, 1.0, 750_000_000, 600_000_000, 0.75, 0.80, 0.10, 0.0, 0.04, 0.75, 0.90),
]

NUM_BORROWERS = 400
SEED = 7


def reserve_json(row):
    symbol, dec, price, supplied, borrowed, ltv, lt, rf, base, s1, s2, uopt = row
    return {
        "symbol": symbol,
        "decimals": dec,
        "price": {"priceInEth": str(int(price * 10**8))},
        "totalATokenSupply": str(int(supplied * 10**dec)),
        "totalCurrentVariableDebt": str(int(borrowed * 10**dec)),
        "baseLTVasCollateral": str(int(ltv * BPS)),
        "reserveLiquidationThreshold": str(int(lt * BPS)),
        "reserveFactor": str(int(rf * BPS)),
        "optimalUtilisationRate": str(int(uopt * RAY)),
        "baseVariableBorrowRate": str(int(base * RAY)),
        "variableRateSlope1": str(int(s1 * RAY)),
        "variableRateSlope2": str(int(s2 * RAY)),
    }


def borrower_json(rng, index, by_symbol):
    """One borrower: eth like or btc collateral, stablecoin debt, a few with a leverage loop."""
    collateral_symbol = rng.choices(["WETH", "wstETH", "WBTC"], weights=[5, 3, 2])[0]
    collateral_usd = rng.lognormvariate(11.5, 1.3)
    threshold = by_symbol[collateral_symbol][6]
    # target health factor between 1.02 and 2.5, skewed towards the risky end
    target_hf = 1.02 + (2.5 - 1.02) * rng.random() ** 1.6
    debt_usd = collateral_usd * threshold / target_hf
    debt_symbol = rng.choices(["USDC", "USDT", "DAI"], weights=[5, 3, 2])[0]

    def entry(symbol, supplied_usd, borrowed_usd, enabled):
        row = by_symbol[symbol]
        dec, price = row[1], row[2]
        return {
            "currentATokenBalance": str(int(supplied_usd / price * 10**dec)),
            "currentVariableDebt": str(int(borrowed_usd / price * 10**dec)),
            "usageAsCollateralEnabledOnUser": enabled,
            "reserve": {"symbol": symbol, "decimals": dec},
        }

    return {
        "id": f"0x{index:040x}",
        "reserves": [
            entry(collateral_symbol, collateral_usd, 0, True),
            entry(debt_symbol, 0, debt_usd, False),
        ],
    }


def main():
    rng = random.Random(SEED)
    by_symbol = {row[0]: row for row in RESERVES}
    data = {
        "reserves": [reserve_json(row) for row in RESERVES],
        "users": [borrower_json(rng, i + 1, by_symbol) for i in range(NUM_BORROWERS)],
    }
    path = Path(__file__).with_name("aave_sample.json")
    path.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
