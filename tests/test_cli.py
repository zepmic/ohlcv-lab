from unittest.mock import patch

import pytest
import requests

from ohlcv_lab import cli
from ohlcv_lab.models import Candle
from ohlcv_lab.storage import connect, fetch_candles, upsert_candles


def _candle(timestamp: int, close: float = 1.5) -> Candle:
    return Candle(timestamp, open=1.0, high=2.0, low=0.5, close=close, volume=10.0)


def test_fetch_stores_candles(tmp_path, capsys):
    db = tmp_path / "nested" / "candles.db"
    with patch.object(cli, "fetch_klines", return_value=[_candle(0)]) as fetch:
        code = cli.main(["fetch", "--symbol", "btc/usdt", "--limit", "5", "--db", str(db)])

    assert code == 0
    fetch.assert_called_once_with("BTC/USDT", "1h", limit=5)
    assert fetch_candles(connect(str(db)), "BTC/USDT", "1h") == [_candle(0)]
    assert "stored 1 candles for BTC/USDT 1h" in capsys.readouterr().out


def test_fetch_caps_limit_at_binance_maximum(tmp_path):
    with patch.object(cli, "fetch_klines", return_value=[]) as fetch:
        cli.main(
            ["fetch", "--symbol", "BTC/USDT", "--limit", "5000", "--db", str(tmp_path / "c.db")]
        )

    assert fetch.call_args.kwargs["limit"] == 1000


@pytest.mark.parametrize(
    ("since", "start_time"),
    [
        ("2024-01-01", 1_704_067_200_000),
        ("2024-01-01T12:30", 1_704_112_200_000),
        ("2024-01-01T02:00+02:00", 1_704_067_200_000),
    ],
)
def test_fetch_since_stores_range_up_to_now(tmp_path, since, start_time):
    db = str(tmp_path / "candles.db")
    candles = [_candle(start_time)]
    with patch.object(cli, "fetch_klines_range", return_value=candles) as fetch:
        code = cli.main(["fetch", "--symbol", "btc/usdt", "--since", since, "--db", db])

    assert code == 0
    symbol, interval, start, end = fetch.call_args.args
    assert (symbol, interval, start) == ("BTC/USDT", "1h", start_time)
    assert end > start
    assert fetch_candles(connect(db), "BTC/USDT", "1h") == candles


def test_fetch_reports_request_errors(tmp_path, capsys):
    db = tmp_path / "candles.db"
    error = requests.ConnectionError("HTTPSConnectionPool: max retries exceeded")
    with patch.object(cli, "fetch_klines", side_effect=error):
        code = cli.main(["fetch", "--symbol", "BTC/USDT", "--db", str(db)])

    assert code == 1
    assert capsys.readouterr().err == (
        "error: could not connect to Binance, check your network connection\n"
    )
    assert not db.exists()


def _response(status: int, body: bytes, reason: str) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response.reason = reason
    response._content = body
    return response


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            requests.HTTPError(
                response=_response(
                    400, b'{"code":-1121,"msg":"Invalid symbol."}', "Bad Request"
                )
            ),
            "Binance returned HTTP 400: Invalid symbol.",
        ),
        (
            requests.HTTPError(response=_response(502, b"<html>", "Bad Gateway")),
            "Binance returned HTTP 502: Bad Gateway",
        ),
        (
            requests.HTTPError(response=_response(503, b"[]", "Service Unavailable")),
            "Binance returned HTTP 503: Service Unavailable",
        ),
        (requests.ConnectTimeout("slow"), "request to Binance timed out"),
        (requests.ReadTimeout("slow"), "request to Binance timed out"),
        (
            requests.JSONDecodeError("Expecting value", "", 0),
            "Binance sent a response that is not valid JSON",
        ),
    ],
)
def test_fetch_describes_request_errors(tmp_path, capsys, error, message):
    db = str(tmp_path / "candles.db")
    with patch.object(cli, "fetch_klines", side_effect=error):
        code = cli.main(["fetch", "--symbol", "BTC/USDT", "--db", db])

    assert code == 1
    assert capsys.readouterr().err == f"error: {message}\n"


def test_show_names_the_broken_database(tmp_path, capsys):
    db = tmp_path / "candles.db"
    db.write_text("this is not a database " * 10)

    code = cli.main(["show", "BTC/USDT", "--db", str(db)])

    assert code == 1
    assert capsys.readouterr().err == f"error: database {db}: file is not a database\n"


def test_fetch_can_be_interrupted(tmp_path, capsys):
    db = tmp_path / "candles.db"
    with patch.object(cli, "fetch_klines", side_effect=KeyboardInterrupt):
        code = cli.main(["fetch", "--symbol", "BTC/USDT", "--db", str(db)])

    assert code == 130
    assert capsys.readouterr().err == "interrupted\n"
    assert not db.exists()


@pytest.mark.parametrize(
    ("is_terminal", "progress"),
    [
        (
            True,
            "\rfetched 1000 candles up to 1970-01-01 01:00"
            "\rfetched 1500 candles up to 1970-01-01 02:00\n",
        ),
        (False, ""),
    ],
)
def test_fetch_since_shows_progress_only_on_terminal(
    tmp_path, capsys, is_terminal, progress
):
    def fetch(*args, on_progress):
        if on_progress is not None:
            on_progress(1000, 3_600_000)
            on_progress(1500, 7_200_000)
        return []

    argv = ["fetch", "--symbol", "BTC/USDT", "--since", "1970-01-01"]
    with patch.object(cli, "fetch_klines_range", side_effect=fetch):
        with patch.object(cli.sys.stderr, "isatty", return_value=is_terminal):
            cli.main([*argv, "--db", str(tmp_path / "candles.db")])

    assert capsys.readouterr().err == progress


def test_fetch_since_ends_progress_line_before_error(tmp_path, capsys):
    def fetch(*args, on_progress):
        on_progress(1000, 3_600_000)
        raise requests.ReadTimeout("slow")

    argv = ["fetch", "--symbol", "BTC/USDT", "--since", "1970-01-01"]
    with patch.object(cli, "fetch_klines_range", side_effect=fetch):
        with patch.object(cli.sys.stderr, "isatty", return_value=True):
            cli.main([*argv, "--db", str(tmp_path / "candles.db")])

    assert capsys.readouterr().err == (
        "\rfetched 1000 candles up to 1970-01-01 01:00\n"
        "error: request to Binance timed out\n"
    )


def test_non_numeric_limit_is_explained(capsys):
    with pytest.raises(SystemExit):
        cli.main(["show", "BTC/USDT", "--limit", "abc"])

    assert "--limit: not a whole number: 'abc'" in capsys.readouterr().err


def test_show_prints_newest_candles(tmp_path, capsys):
    db = str(tmp_path / "candles.db")
    candles = [_candle(0), _candle(3_600_000, 1.25), _candle(7_200_000, 1.75)]
    upsert_candles(connect(db), "BTC/USDT", "1h", candles)

    code = cli.main(["show", "BTC/USDT", "--limit", "2", "--db", db])

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "1970-01-01 01:00  1.0 2.0 0.5 1.25 10.0",
        "1970-01-01 02:00  1.0 2.0 0.5 1.75 10.0",
    ]


def test_show_without_database_does_not_create_one(tmp_path, capsys):
    db = tmp_path / "candles.db"

    code = cli.main(["show", "BTC/USDT", "--db", str(db)])

    assert code == 1
    assert "no stored candles" in capsys.readouterr().err
    assert not db.exists()


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["show", "BTC/USDT", "--limit", "0"],
        ["fetch", "--symbol", "BTC/USDT", "--limit", "abc"],
        ["fetch", "--symbol", "BTC/USDT", "--interval", "7m"],
        ["fetch"],
        ["fetch", "--symbol", "BTC/USDT", "--since", "yesterday"],
        ["fetch", "--symbol", "BTC/USDT", "--since", "2024-01-01", "--limit", "5"],
    ],
)
def test_invalid_arguments_exit_with_usage_error(argv):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(argv)

    assert exit_info.value.code == 2


def _store_hourly(db: str, closes: list[float]) -> None:
    candles = [_candle(i * 3_600_000, close) for i, close in enumerate(closes)]
    upsert_candles(connect(db), "BTC/USDT", "1h", candles)


def test_indicators_prints_default_columns(tmp_path, capsys):
    db = str(tmp_path / "candles.db")
    _store_hourly(db, [1.5] * 25)

    code = cli.main(["indicators", "btc/usdt", "--limit", "2", "--db", db])

    assert code == 0
    header, *rows = capsys.readouterr().out.splitlines()
    assert header.split() == ["time", "(UTC)", "close", "sma_20", "ema_20", "rsi_14"]
    assert [row.split() for row in rows] == [
        ["1970-01-01", "23:00", "1.5", "1.5", "1.5", "50"],
        ["1970-01-02", "00:00", "1.5", "1.5", "1.5", "50"],
    ]
    assert len({len(line) for line in [header, *rows]}) == 1


def test_indicators_uses_history_before_limit(tmp_path, capsys):
    db = str(tmp_path / "candles.db")
    _store_hourly(db, [1.0, 1.5, 1.25])

    argv = ["indicators", "BTC/USDT", "--indicator", "simple_returns"]
    cli.main([*argv, "--limit", "1", "--db", db])

    row = capsys.readouterr().out.splitlines()[1]
    assert row.split()[2:] == ["1.25", "-0.16666667"]


def test_indicators_marks_undefined_values(tmp_path, capsys):
    db = str(tmp_path / "candles.db")
    _store_hourly(db, [1.5])

    code = cli.main(["indicators", "BTC/USDT", "--db", db])

    assert code == 0
    row = capsys.readouterr().out.splitlines()[1]
    assert row.split()[2:] == ["1.5", "-", "-", "-"]


def test_indicators_splits_multiple_series_into_columns(tmp_path, capsys):
    db = str(tmp_path / "candles.db")
    _store_hourly(db, [1.5])

    argv = ["indicators", "BTC/USDT", "--db", db]
    cli.main([*argv, "--indicator", "macd", "--indicator", "bollinger_bands"])

    header = capsys.readouterr().out.splitlines()[0]
    assert header.split()[3:] == [
        "macd",
        "macd_signal",
        "macd_histogram",
        "bb_middle",
        "bb_upper",
        "bb_lower",
    ]


def test_indicators_annualizes_volatility_by_interval(tmp_path):
    db = str(tmp_path / "candles.db")
    _store_hourly(db, [1.5])

    argv = ["indicators", "BTC/USDT", "--indicator", "rolling_volatility"]
    with patch.object(cli, "compute_indicator", return_value=[None]) as compute:
        cli.main([*argv, "--db", db])

    assert compute.call_args.kwargs == {"periods_per_year": 8760}


def test_indicators_without_database_does_not_create_one(tmp_path, capsys):
    db = tmp_path / "candles.db"

    code = cli.main(["indicators", "BTC/USDT", "--db", str(db)])

    assert code == 1
    assert "no stored candles" in capsys.readouterr().err
    assert not db.exists()


def test_indicators_rejects_unknown_name():
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["indicators", "BTC/USDT", "--indicator", "vwap"])

    assert exit_info.value.code == 2
