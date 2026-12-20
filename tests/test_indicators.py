import math

import pytest

from ohlcv_lab.exceptions import UnknownIndicatorError
from ohlcv_lab.indicators import (
    INDICATORS,
    atr,
    bollinger_bands,
    compute_indicator,
    ema,
    log_returns,
    macd,
    rolling_volatility,
    rsi,
    sma,
    simple_returns,
)
from ohlcv_lab.models import Candle


def _candles(closes: list[float]) -> list[Candle]:
    return [
        Candle(timestamp=i, open=close, high=close, low=close, close=close, volume=1.0)
        for i, close in enumerate(closes)
    ]


def test_sma_leaves_leading_entries_as_none():
    candles = _candles([1.0, 2.0, 3.0, 4.0, 5.0])

    result = sma(candles, period=3)

    assert result == [None, None, 2.0, 3.0, 4.0]


def test_sma_with_period_one_equals_close_prices():
    candles = _candles([1.0, 2.0, 3.0])

    result = sma(candles, period=1)

    assert result == [1.0, 2.0, 3.0]


def test_sma_with_period_larger_than_candles_is_all_none():
    candles = _candles([1.0, 2.0])

    result = sma(candles, period=3)

    assert result == [None, None]


def test_sma_with_empty_candles_returns_empty_list():
    assert sma([], period=3) == []


def test_sma_rejects_non_positive_period():
    with pytest.raises(ValueError):
        sma(_candles([1.0, 2.0]), period=0)


def test_ema_seeds_with_sma_and_then_smooths():
    candles = _candles([10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0])

    result = ema(candles, period=3)

    assert result[0] is None
    assert result[1] is None
    assert result[2] == pytest.approx(13.333333333333334)
    assert result[3] == pytest.approx(16.666666666666668)
    assert result[4] == pytest.approx(13.333333333333334)
    assert result[5] == pytest.approx(16.666666666666668)
    assert result[6] == pytest.approx(13.333333333333334)


def test_ema_with_period_larger_than_candles_is_all_none():
    candles = _candles([1.0, 2.0])

    result = ema(candles, period=3)

    assert result == [None, None]


def test_ema_with_empty_candles_returns_empty_list():
    assert ema([], period=3) == []


def test_ema_rejects_non_positive_period():
    with pytest.raises(ValueError):
        ema(_candles([1.0, 2.0]), period=0)


def test_rsi_seeds_with_average_gain_and_loss_and_then_smooths():
    candles = _candles([44.00, 44.25, 44.5, 43.75, 44.5, 44.0])

    result = rsi(candles, period=4)

    assert result[:4] == [None, None, None, None]
    assert result[4] == pytest.approx(62.5)
    assert result[5] == pytest.approx(46.875)


def test_rsi_is_100_when_there_are_only_gains():
    candles = _candles([1.0, 2.0, 3.0, 4.0, 5.0])

    result = rsi(candles, period=3)

    assert result[:3] == [None, None, None]
    assert result[3] == pytest.approx(100.0)
    assert result[4] == pytest.approx(100.0)


def test_rsi_with_minimal_number_of_candles_sets_single_value():
    candles = _candles([1.0, 2.0, 3.0])

    result = rsi(candles, period=2)

    assert result == [None, None, 100.0]


def test_rsi_with_period_larger_than_candles_is_all_none():
    candles = _candles([1.0, 2.0])

    result = rsi(candles, period=3)

    assert result == [None, None]


def test_rsi_with_empty_candles_returns_empty_list():
    assert rsi([], period=3) == []


def test_rsi_rejects_non_positive_period():
    with pytest.raises(ValueError):
        rsi(_candles([1.0, 2.0]), period=0)


def test_macd_lines_up_the_macd_signal_and_histogram():
    candles = _candles([10.0, 20.0, 10.0, 20.0, 10.0, 20.0, 10.0, 20.0])

    macd_line, signal_line, histogram = macd(
        candles, fast_period=2, slow_period=3, signal_period=2
    )

    assert macd_line[:2] == [None, None]
    assert macd_line[2] == pytest.approx(-1.666666666666666)
    assert macd_line[3] == pytest.approx(0.5555555555555536)
    assert macd_line[7] == pytest.approx(0.8299039780521262)

    assert signal_line[:3] == [None, None, None]
    assert signal_line[3] == pytest.approx(-0.5555555555555562)
    assert signal_line[7] == pytest.approx(0.39551897576588924)

    assert histogram[:3] == [None, None, None]
    assert histogram[3] == pytest.approx(1.1111111111111098)
    assert histogram[7] == pytest.approx(0.434385002286237)


def test_macd_with_candles_shorter_than_slow_period_is_all_none():
    candles = _candles([1.0, 2.0])

    macd_line, signal_line, histogram = macd(
        candles, fast_period=2, slow_period=3, signal_period=2
    )

    assert macd_line == [None, None]
    assert signal_line == [None, None]
    assert histogram == [None, None]


def test_macd_with_empty_candles_returns_empty_lists():
    macd_line, signal_line, histogram = macd([], fast_period=2, slow_period=3, signal_period=2)

    assert macd_line == []
    assert signal_line == []
    assert histogram == []


def test_macd_rejects_non_positive_periods():
    candles = _candles([1.0, 2.0, 3.0, 4.0, 5.0])
    with pytest.raises(ValueError):
        macd(candles, fast_period=0, slow_period=3, signal_period=2)
    with pytest.raises(ValueError):
        macd(candles, fast_period=2, slow_period=0, signal_period=2)
    with pytest.raises(ValueError):
        macd(candles, fast_period=2, slow_period=3, signal_period=0)


def test_bollinger_bands_middle_band_matches_sma():
    candles = _candles([1.0, 2.0, 3.0, 4.0, 5.0])

    middle, _upper, _lower = bollinger_bands(candles, period=3, num_std=2.0)

    assert middle == sma(candles, period=3)


def test_bollinger_bands_upper_and_lower_track_standard_deviation():
    candles = _candles([1.0, 2.0, 3.0, 4.0, 5.0])

    middle, upper, lower = bollinger_bands(candles, period=3, num_std=2.0)

    assert middle[:2] == [None, None]
    assert upper[:2] == [None, None]
    assert lower[:2] == [None, None]

    assert upper[2] == pytest.approx(3.632993161855452)
    assert lower[2] == pytest.approx(0.3670068381445475)
    assert upper[4] == pytest.approx(5.632993161855452)
    assert lower[4] == pytest.approx(2.3670068381445475)


def test_bollinger_bands_with_zero_std_collapses_to_middle_band():
    candles = _candles([1.0, 5.0, 2.0, 8.0])

    middle, upper, lower = bollinger_bands(candles, period=2, num_std=0.0)

    assert upper == middle
    assert lower == middle


def test_bollinger_bands_with_period_larger_than_candles_is_all_none():
    candles = _candles([1.0, 2.0])

    middle, upper, lower = bollinger_bands(candles, period=3)

    assert middle == [None, None]
    assert upper == [None, None]
    assert lower == [None, None]


def test_bollinger_bands_with_empty_candles_returns_empty_lists():
    middle, upper, lower = bollinger_bands([], period=3)

    assert middle == []
    assert upper == []
    assert lower == []


def test_bollinger_bands_rejects_negative_num_std():
    with pytest.raises(ValueError):
        bollinger_bands(_candles([1.0, 2.0, 3.0]), period=2, num_std=-1.0)


def test_bollinger_bands_rejects_non_positive_period():
    with pytest.raises(ValueError):
        bollinger_bands(_candles([1.0, 2.0]), period=0)


def _ohlc(rows: list[tuple[float, float, float]]) -> list[Candle]:
    return [
        Candle(timestamp=i, open=close, high=high, low=low, close=close, volume=1.0)
        for i, (high, low, close) in enumerate(rows)
    ]


def test_atr_seeds_with_mean_true_range_and_smooths_after():
    candles = _ohlc(
        [(10.0, 8.0, 9.0), (11.0, 9.0, 10.0), (14.0, 10.0, 13.0), (13.0, 11.0, 12.0)]
    )

    result = atr(candles, period=3)

    # true ranges: 2, 2, 4, 2
    assert result[:2] == [None, None]
    assert result[2] == pytest.approx(8 / 3)
    assert result[3] == pytest.approx((8 / 3 * 2 + 2) / 3)


def test_atr_true_range_includes_gap_from_previous_close():
    candles = _ohlc([(10.0, 9.0, 9.5), (16.0, 15.0, 15.5)])

    result = atr(candles, period=1)

    assert result == [1.0, 6.5]


def test_atr_with_period_larger_than_candles_is_all_none():
    assert atr(_ohlc([(2.0, 1.0, 1.5)]), period=2) == [None]


def test_atr_with_empty_candles_returns_empty_list():
    assert atr([], period=3) == []


def test_atr_rejects_non_positive_period():
    with pytest.raises(ValueError):
        atr(_ohlc([(2.0, 1.0, 1.5)]), period=0)


def test_rolling_volatility_matches_sample_std_of_log_returns():
    closes = [100.0, 110.0, 99.0, 108.9]
    returns = [math.log(closes[i] / closes[i - 1]) for i in range(1, 4)]
    mean = sum(returns) / 3
    std = math.sqrt(sum((r - mean) ** 2 for r in returns) / 2)

    result = rolling_volatility(_candles(closes), period=3, periods_per_year=365)

    assert result[:3] == [None, None, None]
    assert result[3] == pytest.approx(std * math.sqrt(365))


def test_rolling_volatility_uses_sliding_window():
    closes = [100.0, 101.0, 103.0, 102.0, 105.0]

    result = rolling_volatility(_candles(closes), period=2, periods_per_year=1)

    r = [math.log(closes[i] / closes[i - 1]) for i in range(1, 5)]
    assert result[:2] == [None, None]
    assert result[3] == pytest.approx(abs(r[2] - r[1]) / math.sqrt(2))
    assert result[4] == pytest.approx(abs(r[3] - r[2]) / math.sqrt(2))


def test_rolling_volatility_of_constant_growth_is_zero():
    closes = [100.0 * 1.01**i for i in range(6)]

    result = rolling_volatility(_candles(closes), period=3)

    assert result[3:] == [pytest.approx(0.0, abs=1e-12)] * 3


def test_rolling_volatility_with_too_few_candles_is_all_none():
    assert rolling_volatility(_candles([1.0, 2.0]), period=2) == [None, None]


def test_rolling_volatility_with_empty_candles_returns_empty_list():
    assert rolling_volatility([], period=2) == []


def test_rolling_volatility_rejects_invalid_arguments():
    with pytest.raises(ValueError):
        rolling_volatility(_candles([1.0, 2.0, 3.0]), period=1)
    with pytest.raises(ValueError):
        rolling_volatility(_candles([1.0, 2.0, 3.0]), period=2, periods_per_year=0)


def test_simple_returns_are_relative_changes_with_leading_none():
    result = simple_returns(_candles([100.0, 110.0, 99.0]))

    assert result[0] is None
    assert result[1] == pytest.approx(0.10)
    assert result[2] == pytest.approx(-0.10)


def test_log_returns_are_log_of_close_ratios_with_leading_none():
    result = log_returns(_candles([100.0, 110.0, 99.0]))

    assert result[0] is None
    assert result[1] == pytest.approx(math.log(1.1))
    assert result[2] == pytest.approx(math.log(0.9))


def test_log_returns_add_up_to_total_log_return():
    closes = [100.0, 104.0, 98.0, 120.0]

    result = log_returns(_candles(closes))

    assert sum(r for r in result if r is not None) == pytest.approx(
        math.log(closes[-1] / closes[0])
    )


def test_returns_with_single_or_no_candle():
    assert simple_returns([]) == []
    assert log_returns([]) == []
    assert simple_returns(_candles([5.0])) == [None]
    assert log_returns(_candles([5.0])) == [None]


def test_compute_indicator_matches_direct_call():
    candles = _candles([1.0, 2.0, 4.0, 3.0, 5.0, 6.0])

    assert compute_indicator("sma", candles, period=3) == sma(candles, 3)
    assert compute_indicator("macd", candles, fast_period=2, slow_period=3) == macd(
        candles, fast_period=2, slow_period=3
    )
    assert compute_indicator("log_returns", candles) == log_returns(candles)


def test_compute_indicator_uses_default_parameters():
    candles = _candles([float(i + 1) for i in range(20)])

    assert compute_indicator("atr", candles) == atr(candles)


def test_compute_indicator_rejects_unknown_name():
    with pytest.raises(UnknownIndicatorError, match="unknown indicator 'foo'"):
        compute_indicator("foo", _candles([1.0, 2.0]))


def test_compute_indicator_passes_through_invalid_parameters():
    with pytest.raises(ValueError):
        compute_indicator("sma", _candles([1.0, 2.0]), period=0)


def test_registry_names_resolve_to_callables():
    assert all(callable(func) for func in INDICATORS.values())
