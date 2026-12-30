"""Command line interface to fetch candles, show them and their indicators."""

import argparse
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import requests

from ohlcv_lab.binance import (
    INTERVAL_MS,
    MAX_LIMIT,
    fetch_klines,
    fetch_klines_range,
)
from ohlcv_lab.config import DEFAULT_DATA_PATH, DEFAULT_INTERVAL
from ohlcv_lab.exceptions import OhlcvLabError
from ohlcv_lab.indicators import INDICATORS, compute_indicator
from ohlcv_lab.models import Candle
from ohlcv_lab.storage import connect, fetch_candles, upsert_candles

DEFAULT_DB_PATH = str(Path(DEFAULT_DATA_PATH) / "candles.db")
DEFAULT_FETCH_LIMIT = 500
DEFAULT_SHOW_LIMIT = 20
DEFAULT_INDICATORS = ["sma", "ema", "rsi"]
# Only for the indicators that have no default period of their own.
DEFAULT_PERIODS = {"sma": 20, "ema": 20, "rsi": 14}
# Column names for the indicators that return more than one series.
SERIES_NAMES = {
    "macd": ("macd", "macd_signal", "macd_histogram"),
    "bollinger_bands": ("bb_middle", "bb_upper", "bb_lower"),
}
YEAR_MS = 365 * 86_400_000


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface and return the exit code."""
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (OhlcvLabError, requests.RequestException, sqlite3.Error, OSError) as error:
        print(f"error: {_describe_error(error, args.db)}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with the subcommands."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--interval", choices=INTERVAL_MS, default=DEFAULT_INTERVAL)
    common.add_argument("--db", default=DEFAULT_DB_PATH, help="SQLite database file")

    parser = argparse.ArgumentParser(
        prog="ohlcv-lab", description="Fetch and show OHLCV candles."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    fetch = commands.add_parser(
        "fetch", parents=[common], help="download candles from Binance"
    )
    fetch.add_argument(
        "--symbol", type=str.upper, required=True, help='for example "BTC/USDT"'
    )
    amount = fetch.add_mutually_exclusive_group()
    amount.add_argument(
        "--since",
        type=_utc_milliseconds,
        help="fetch all candles from this ISO date or time on, UTC by default",
    )
    amount.add_argument(
        "--limit",
        type=_positive_int,
        default=DEFAULT_FETCH_LIMIT,
        help=f"number of newest candles, at most {MAX_LIMIT} (default: %(default)s)",
    )
    fetch.set_defaults(handler=_run_fetch)

    show = commands.add_parser("show", parents=[common], help="print stored candles")
    show.add_argument("symbol", type=str.upper, help='for example "BTC/USDT"')
    show.add_argument(
        "--limit",
        type=_positive_int,
        default=DEFAULT_SHOW_LIMIT,
        help="number of newest candles (default: %(default)s)",
    )
    show.set_defaults(handler=_run_show)

    indicators = commands.add_parser(
        "indicators", parents=[common], help="print indicators of stored candles"
    )
    indicators.add_argument("symbol", type=str.upper, help='for example "BTC/USDT"')
    indicators.add_argument(
        "--indicator",
        action="append",
        choices=INDICATORS,
        help=f"can be repeated (default: {', '.join(DEFAULT_INDICATORS)})",
    )
    indicators.add_argument(
        "--limit",
        type=_positive_int,
        default=DEFAULT_SHOW_LIMIT,
        help="number of newest rows (default: %(default)s)",
    )
    indicators.set_defaults(handler=_run_indicators)
    return parser


def _run_fetch(args: argparse.Namespace) -> int:
    """Fetch the newest candles, or all since a start time, and store them."""
    if args.since is None:
        limit = min(args.limit, MAX_LIMIT)
        candles = fetch_klines(args.symbol, args.interval, limit=limit)
    else:
        now = int(datetime.now(timezone.utc).timestamp() * 1000)
        candles = _fetch_range_with_progress(args, now)
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(args.db)) as connection:
        upsert_candles(connection, args.symbol, args.interval, candles)
    print(f"stored {len(candles)} candles for {args.symbol} {args.interval}")
    return 0


def _fetch_range_with_progress(
    args: argparse.Namespace, end_time: int
) -> list[Candle]:
    """Fetch all candles since args.since, showing progress on a terminal."""
    printed = False

    def report(count: int, newest: int) -> None:
        nonlocal printed
        line = f"\rfetched {count} candles up to {_format_time(newest)}"
        print(line, end="", file=sys.stderr, flush=True)
        printed = True

    try:
        return fetch_klines_range(
            args.symbol,
            args.interval,
            args.since,
            end_time,
            # Redirected output should not collect the rewritten progress line.
            on_progress=report if sys.stderr.isatty() else None,
        )
    finally:
        # End the progress line so that later messages start on their own line.
        if printed:
            print(file=sys.stderr)


def _describe_error(error: Exception, db: str) -> str:
    """Turn an exception into a short message for the user."""
    if isinstance(error, requests.HTTPError) and error.response is not None:
        response = error.response
        return f"Binance returned HTTP {response.status_code}: {_reason(response)}"
    # Timeout comes first because a connect timeout is also a ConnectionError.
    if isinstance(error, requests.Timeout):
        return "request to Binance timed out"
    if isinstance(error, requests.ConnectionError):
        return "could not connect to Binance, check your network connection"
    if isinstance(error, requests.JSONDecodeError):
        return "Binance sent a response that is not valid JSON"
    if isinstance(error, sqlite3.Error):
        return f"database {db}: {error}"
    return str(error)


def _reason(response: requests.Response) -> str:
    """Return the message from a Binance error body, or the HTTP reason phrase."""
    try:
        return str(response.json()["msg"])
    except (ValueError, KeyError, TypeError):
        return str(response.reason)


def _run_show(args: argparse.Namespace) -> int:
    """Print the newest stored candles, oldest first."""
    candles = _load_candles(args)
    if not candles:
        return 1
    print("time (UTC)        open high low close volume")
    for candle in candles[-args.limit :]:
        print(_format_candle(candle))
    return 0


def _run_indicators(args: argparse.Namespace) -> int:
    """Print a table of indicator values for the newest stored candles."""
    candles = _load_candles(args)
    if not candles:
        return 1
    # Compute on the whole history so the printed rows are already warmed up.
    columns = {
        "time (UTC)": [_format_time(candle.timestamp) for candle in candles],
        "close": [str(candle.close) for candle in candles],
    }
    for name in args.indicator or DEFAULT_INDICATORS:
        for label, values in _indicator_series(name, candles, args.interval):
            columns[label] = [_format_value(value) for value in values]
    newest = {label: cells[-args.limit :] for label, cells in columns.items()}
    print(_format_table(newest))
    return 0


def _load_candles(args: argparse.Namespace) -> list[Candle]:
    """Load the stored candles, reporting on stderr if there are none."""
    candles: list[Candle] = []
    # connect() would create a missing database file, which reading should not do.
    if Path(args.db).exists():
        with closing(connect(args.db)) as connection:
            candles = fetch_candles(connection, args.symbol, args.interval)
    if not candles:
        print(f"no stored candles for {args.symbol} {args.interval}", file=sys.stderr)
    return candles


def _indicator_series(
    name: str, candles: list[Candle], interval: str
) -> list[tuple[str, list[float | None]]]:
    """Compute an indicator and return its series with their column names."""
    params: dict[str, int] = {}
    label = name
    if name in DEFAULT_PERIODS:
        params["period"] = DEFAULT_PERIODS[name]
        label = f"{name}_{params['period']}"
    elif name == "rolling_volatility":
        # Annualize by the number of candles in a year, not by days.
        params["periods_per_year"] = round(YEAR_MS / INTERVAL_MS[interval])
    result = compute_indicator(name, candles, **params)
    if name in SERIES_NAMES:
        return list(zip(SERIES_NAMES[name], result))
    return [(label, result)]


def _format_value(value: float | None) -> str:
    """Format an indicator value, with "-" where it is not defined yet."""
    return "-" if value is None else f"{value:.8g}"


def _format_table(columns: dict[str, list[str]]) -> str:
    """Lay out columns of equal length under their names, right aligned."""
    widths = [max(map(len, [name, *cells])) for name, cells in columns.items()]
    rows = [tuple(columns), *zip(*columns.values())]
    return "\n".join(
        "  ".join(cell.rjust(width) for cell, width in zip(row, widths))
        for row in rows
    )


def _format_candle(candle: Candle) -> str:
    """Format a candle as one line with a readable UTC open time."""
    return (
        f"{_format_time(candle.timestamp)}  {candle.open} {candle.high} "
        f"{candle.low} {candle.close} {candle.volume}"
    )


def _format_time(timestamp: int) -> str:
    """Format milliseconds since the epoch as a UTC date and time."""
    moment = datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc)
    return f"{moment:%Y-%m-%d %H:%M}"


def _utc_milliseconds(value: str) -> int:
    """Parse an ISO 8601 date or time as milliseconds since the epoch."""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an ISO date or time: {value!r}") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp() * 1000)


def _positive_int(value: str) -> int:
    """Parse a command line value as an integer greater than zero."""
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {value!r}") from None
    if number <= 0:
        raise argparse.ArgumentTypeError(f"must be > 0, got {number}")
    return number


if __name__ == "__main__":
    sys.exit(main())
