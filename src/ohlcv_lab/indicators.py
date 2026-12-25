"""Indicators computed on candle closing prices."""

import math
from collections.abc import Callable
from typing import Any

from ohlcv_lab.exceptions import UnknownIndicatorError
from ohlcv_lab.models import Candle


def sma(candles: list[Candle], period: int) -> list[float | None]:
    """Compute the simple moving average of closing prices over `period` candles.

    Returns one value per candle, in the same order as `candles`. The first
    `period - 1` entries are None because there are not yet enough candles
    to average.
    """
    if period < 1:
        raise ValueError(f"period must be >= 1, got {period}")
    closes = [candle.close for candle in candles]
    result: list[float | None] = [None] * len(closes)
    window_sum = 0.0
    for i, close in enumerate(closes):
        window_sum += close
        if i >= period:
            window_sum -= closes[i - period]
        if i >= period - 1:
            result[i] = window_sum / period
    return result


def ema(candles: list[Candle], period: int) -> list[float | None]:
    """Compute the exponential moving average of closing prices over `period` candles.

    Uses the standard smoothing factor `2 / (period + 1)`. The first
    `period - 1` entries are None, like `sma`; the entry at index `period - 1`
    seeds the average with the simple moving average of the first `period`
    closes, and every later entry builds on the previous EMA value.
    """
    return _ema(_closes(candles), period)


def _ema(values: list[float], period: int) -> list[float | None]:
    if period < 1:
        raise ValueError(f"period must be >= 1, got {period}")
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    multiplier = 2 / (period + 1)
    previous = sum(values[:period]) / period
    result[period - 1] = previous
    for i in range(period, len(values)):
        previous = (values[i] - previous) * multiplier + previous
        result[i] = previous
    return result


def _closes(candles: list[Candle]) -> list[float]:
    return [candle.close for candle in candles]


def rsi(candles: list[Candle], period: int) -> list[float | None]:
    """Compute the relative strength index of closing prices over `period` candles.

    Uses Wilder's smoothing method. Returns one value per candle, in the
    same order as `candles`. The first `period` entries are None because
    at least `period` price changes are needed to seed the average gain
    and loss; the entry at index `period` seeds the averages with the
    simple mean of the first `period` gains and losses, and every later
    entry smooths the previous averages with the next gain or loss.
    """
    if period < 1:
        raise ValueError(f"period must be >= 1, got {period}")
    closes = [candle.close for candle in candles]
    result: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return result
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    result[period] = _rsi_from_averages(avg_gain, avg_loss)
    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        result[i + 1] = _rsi_from_averages(avg_gain, avg_loss)
    return result


def _rsi_from_averages(avg_gain: float, avg_loss: float) -> float:
    if avg_gain == 0 and avg_loss == 0:
        return 50.0
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)


def macd(
    candles: list[Candle],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Compute the MACD of closing prices.

    Returns three lists of the same length as `candles`: the MACD line
    (the `fast_period` EMA minus the `slow_period` EMA of closes), the
    signal line (the `signal_period` EMA of the MACD line), and the
    histogram (the MACD line minus the signal line). Entries are None
    wherever the underlying EMA is not yet defined.
    """
    if signal_period < 1:
        raise ValueError(f"signal_period must be >= 1, got {signal_period}")
    fast_ema = ema(candles, fast_period)
    slow_ema = ema(candles, slow_period)
    macd_line: list[float | None] = [
        fast - slow if fast is not None and slow is not None else None
        for fast, slow in zip(fast_ema, slow_ema)
    ]
    start = next((i for i, value in enumerate(macd_line) if value is not None), None)
    signal_line: list[float | None] = [None] * len(macd_line)
    if start is not None:
        defined_macd = macd_line[start:]
        for offset, value in enumerate(_ema(defined_macd, signal_period)):
            signal_line[start + offset] = value
    histogram: list[float | None] = [
        macd_value - signal_value
        if macd_value is not None and signal_value is not None
        else None
        for macd_value, signal_value in zip(macd_line, signal_line)
    ]
    return macd_line, signal_line, histogram


def bollinger_bands(
    candles: list[Candle], period: int = 20, num_std: float = 2.0
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Compute Bollinger Bands on closing prices.

    Returns three lists of the same length as `candles`: the middle band
    (the simple moving average over `period` candles), the upper band, and
    the lower band (the middle band plus or minus `num_std` standard
    deviations of closes over the same window). Entries are None wherever
    the underlying simple moving average is not yet defined.
    """
    if not math.isfinite(num_std) or num_std < 0:
        raise ValueError(f"num_std must be finite and >= 0, got {num_std}")
    closes = _closes(candles)
    middle = sma(candles, period)
    upper: list[float | None] = [None] * len(closes)
    lower: list[float | None] = [None] * len(closes)
    for i, mean in enumerate(middle):
        if mean is None:
            continue
        window = closes[i - period + 1 : i + 1]
        variance = sum((close - mean) ** 2 for close in window) / period
        std = math.sqrt(variance)
        upper[i] = mean + num_std * std
        lower[i] = mean - num_std * std
    return middle, upper, lower


def atr(candles: list[Candle], period: int = 14) -> list[float | None]:
    """Compute the average true range over `period` candles.

    The true range of a candle is the largest of its high minus low, the
    distance from the previous close to its high, and the distance from the
    previous close to its low. The first candle has no previous close, so
    its true range is high minus low. Uses Wilder's smoothing. The first
    `period - 1` entries are None; the entry at index `period - 1` is the
    simple mean of the first `period` true ranges, and every later entry
    smooths the previous ATR with the next true range.
    """
    if period < 1:
        raise ValueError(f"period must be >= 1, got {period}")
    true_ranges = [
        _true_range(candle, candles[i - 1].close if i > 0 else None)
        for i, candle in enumerate(candles)
    ]
    result: list[float | None] = [None] * len(candles)
    if len(candles) < period:
        return result
    previous = sum(true_ranges[:period]) / period
    result[period - 1] = previous
    for i in range(period, len(candles)):
        previous = (previous * (period - 1) + true_ranges[i]) / period
        result[i] = previous
    return result


def _true_range(candle: Candle, previous_close: float | None) -> float:
    if previous_close is None:
        return candle.high - candle.low
    return max(
        candle.high - candle.low,
        abs(candle.high - previous_close),
        abs(candle.low - previous_close),
    )


def rolling_volatility(
    candles: list[Candle], period: int = 30, periods_per_year: int = 365
) -> list[float | None]:
    """Compute annualized rolling volatility of closing prices.

    Takes the log returns between consecutive closes, then the sample
    standard deviation of the last `period` returns, scaled by the square
    root of `periods_per_year` (365 for daily candles). The result has one
    value per candle. The first `period` entries are None because `period`
    returns need `period + 1` closes. `period` must be at least 2.
    """
    if period < 2:
        raise ValueError(f"period must be >= 2, got {period}")
    if not math.isfinite(periods_per_year) or periods_per_year < 1:
        raise ValueError(
            f"periods_per_year must be finite and >= 1, got {periods_per_year}"
        )
    closes = _closes(candles)
    returns = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    result: list[float | None] = [None] * len(closes)
    scale = math.sqrt(periods_per_year)
    for i in range(period, len(closes)):
        window = returns[i - period : i]
        mean = sum(window) / period
        variance = sum((r - mean) ** 2 for r in window) / (period - 1)
        result[i] = math.sqrt(variance) * scale
    return result


def simple_returns(candles: list[Candle]) -> list[float | None]:
    """Compute simple returns between consecutive closing prices.

    The return at index `i` is `close[i] / close[i - 1] - 1`. The result has
    one value per candle; the first entry is None because it has no
    previous close.
    """
    closes = _closes(candles)
    result: list[float | None] = [None] * len(closes)
    for i in range(1, len(closes)):
        result[i] = closes[i] / closes[i - 1] - 1
    return result


def log_returns(candles: list[Candle]) -> list[float | None]:
    """Compute log returns between consecutive closing prices.

    The return at index `i` is `ln(close[i] / close[i - 1])`. The result has
    one value per candle; the first entry is None because it has no
    previous close.
    """
    closes = _closes(candles)
    result: list[float | None] = [None] * len(closes)
    for i in range(1, len(closes)):
        result[i] = math.log(closes[i] / closes[i - 1])
    return result


INDICATORS: dict[str, Callable[..., Any]] = {
    "sma": sma,
    "ema": ema,
    "rsi": rsi,
    "macd": macd,
    "bollinger_bands": bollinger_bands,
    "atr": atr,
    "rolling_volatility": rolling_volatility,
    "simple_returns": simple_returns,
    "log_returns": log_returns,
}


def compute_indicator(name: str, candles: list[Candle], **params: Any) -> Any:
    """Compute the indicator registered under `name`.

    Extra keyword arguments are passed on to the indicator function. The
    result is whatever that function returns: one list, or a tuple of lists
    for macd and bollinger_bands. Raises UnknownIndicatorError for a name
    that is not in `INDICATORS`.
    """
    try:
        func = INDICATORS[name]
    except KeyError:
        known = ", ".join(sorted(INDICATORS))
        raise UnknownIndicatorError(
            f"unknown indicator {name!r}, expected one of: {known}"
        ) from None
    return func(candles, **params)
