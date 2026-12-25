"""Properties that should hold for every indicator, including on short series."""

import math
import random

import pytest

from ohlcv_lab.indicators import (
    INDICATORS,
    atr,
    bollinger_bands,
    compute_indicator,
    ema,
    rolling_volatility,
    rsi,
    sma,
)
from ohlcv_lab.models import Candle

PERIOD = 5

# Indicator name, parameters and the number of leading None entries per output.
CASES = [
    ("sma", {"period": PERIOD}, (4,)),
    ("ema", {"period": PERIOD}, (4,)),
    ("rsi", {"period": PERIOD}, (5,)),
    ("macd", {"fast_period": 3, "slow_period": 5, "signal_period": 4}, (4, 7, 7)),
    ("bollinger_bands", {"period": PERIOD}, (4, 4, 4)),
    ("atr", {"period": PERIOD}, (4,)),
    ("rolling_volatility", {"period": PERIOD}, (5,)),
    ("simple_returns", {}, (1,)),
    ("log_returns", {}, (1,)),
]


def _random_candles(length: int, seed: int) -> list[Candle]:
    rng = random.Random(seed)
    candles = []
    close = 100.0
    for i in range(length):
        open_ = close
        close = open_ * math.exp(rng.uniform(-0.1, 0.1))
        high = max(open_, close) * (1 + rng.uniform(0, 0.05))
        low = min(open_, close) * (1 - rng.uniform(0, 0.05))
        candles.append(Candle(i, open_, high, low, close, volume=1.0))
    return candles


def _flat_candles(length: int, price: float = 0.1) -> list[Candle]:
    return [Candle(i, price, price, price, price, volume=0.0) for i in range(length)]


def _outputs(name: str, candles: list[Candle], params: dict) -> tuple:
    result = compute_indicator(name, candles, **params)
    return result if isinstance(result, tuple) else (result,)


def test_every_registered_indicator_is_covered():
    assert {name for name, _, _ in CASES} == set(INDICATORS)


@pytest.mark.parametrize("name, params, warmups", CASES)
@pytest.mark.parametrize("length", range(12))
def test_length_and_warmup_for_short_series(name, params, warmups, length):
    outputs = _outputs(name, _random_candles(length, seed=length), params)

    assert len(outputs) == len(warmups)
    for values, warmup in zip(outputs, warmups):
        leading = min(warmup, length)
        assert len(values) == length
        assert values[:leading] == [None] * leading
        assert all(v is not None and math.isfinite(v) for v in values[leading:])


@pytest.mark.parametrize("name, params, warmups", CASES)
def test_flat_series_gives_finite_values(name, params, warmups):
    outputs = _outputs(name, _flat_candles(20), params)

    for values, warmup in zip(outputs, warmups):
        assert all(math.isfinite(v) for v in values[warmup:])


@pytest.mark.parametrize("name, params, warmups", CASES)
@pytest.mark.parametrize("seed", range(5))
def test_later_candles_do_not_change_earlier_values(name, params, warmups, seed):
    candles = _random_candles(30, seed)
    full = _outputs(name, candles, params)

    for length in range(len(candles)):
        partial = _outputs(name, candles[:length], params)
        assert partial == tuple(values[:length] for values in full)


@pytest.mark.parametrize("seed", range(20))
def test_values_stay_within_their_bounds(seed):
    candles = _random_candles(60, seed)
    closes = [candle.close for candle in candles]
    lowest, highest = min(closes) * (1 - 1e-9), max(closes) * (1 + 1e-9)

    for average in (sma(candles, PERIOD), ema(candles, PERIOD)):
        assert all(lowest <= v <= highest for v in average[PERIOD - 1 :])
    assert all(0 <= v <= 100 for v in rsi(candles, PERIOD)[PERIOD:])
    assert all(v >= 0 for v in atr(candles, PERIOD)[PERIOD - 1 :])
    assert all(v >= 0 for v in rolling_volatility(candles, PERIOD)[PERIOD:])
    middle, upper, lower = bollinger_bands(candles, PERIOD)
    for i in range(PERIOD - 1, len(candles)):
        assert lower[i] <= middle[i] <= upper[i]


def test_flat_series_has_neutral_rsi_and_no_spread():
    candles = _flat_candles(10)

    assert rsi(candles, PERIOD)[PERIOD:] == [50.0] * 5
    assert atr(candles, PERIOD)[PERIOD - 1 :] == [0.0] * 6
    assert rolling_volatility(candles, PERIOD)[PERIOD:] == [0.0] * 5
    middle, upper, lower = bollinger_bands(candles, PERIOD)
    assert upper[PERIOD - 1 :] == pytest.approx(middle[PERIOD - 1 :])
    assert lower[PERIOD - 1 :] == pytest.approx(middle[PERIOD - 1 :])


@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_non_finite_parameters_are_rejected(value):
    candles = _flat_candles(10)

    with pytest.raises(ValueError):
        bollinger_bands(candles, PERIOD, num_std=value)
    with pytest.raises(ValueError):
        rolling_volatility(candles, PERIOD, periods_per_year=value)
