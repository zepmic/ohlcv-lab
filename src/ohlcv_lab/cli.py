"""Command line interface to fetch candles and show the stored ones."""

import argparse
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import requests

from ohlcv_lab.binance import INTERVAL_MS, MAX_LIMIT, fetch_klines
from ohlcv_lab.config import DEFAULT_DATA_PATH, DEFAULT_INTERVAL
from ohlcv_lab.exceptions import OhlcvLabError
from ohlcv_lab.models import Candle
from ohlcv_lab.storage import connect, fetch_candles, upsert_candles

DEFAULT_DB_PATH = str(Path(DEFAULT_DATA_PATH) / "candles.db")
DEFAULT_FETCH_LIMIT = 500
DEFAULT_SHOW_LIMIT = 20


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface and return the exit code."""
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (OhlcvLabError, requests.RequestException, sqlite3.Error, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with the `fetch` and `show` subcommands."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("symbol", type=str.upper, help='for example "BTC/USDT"')
    common.add_argument("--interval", choices=INTERVAL_MS, default=DEFAULT_INTERVAL)
    common.add_argument("--db", default=DEFAULT_DB_PATH, help="SQLite database file")

    parser = argparse.ArgumentParser(
        prog="ohlcv-lab", description="Fetch and show OHLCV candles."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    fetch = commands.add_parser(
        "fetch", parents=[common], help="download recent candles from Binance"
    )
    fetch.add_argument(
        "--limit",
        type=_positive_int,
        default=DEFAULT_FETCH_LIMIT,
        help=f"number of candles, at most {MAX_LIMIT} (default: %(default)s)",
    )
    fetch.set_defaults(handler=_run_fetch)

    show = commands.add_parser("show", parents=[common], help="print stored candles")
    show.add_argument(
        "--limit",
        type=_positive_int,
        default=DEFAULT_SHOW_LIMIT,
        help="number of newest candles (default: %(default)s)",
    )
    show.set_defaults(handler=_run_show)
    return parser


def _run_fetch(args: argparse.Namespace) -> int:
    """Fetch the newest candles and store them."""
    candles = fetch_klines(args.symbol, args.interval, limit=min(args.limit, MAX_LIMIT))
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(args.db)) as connection:
        upsert_candles(connection, args.symbol, args.interval, candles)
    print(f"stored {len(candles)} candles for {args.symbol} {args.interval}")
    return 0


def _run_show(args: argparse.Namespace) -> int:
    """Print the newest stored candles, oldest first."""
    candles: list[Candle] = []
    # connect() would create a missing database file, which show should not do.
    if Path(args.db).exists():
        with closing(connect(args.db)) as connection:
            candles = fetch_candles(connection, args.symbol, args.interval)
    if not candles:
        print(f"no stored candles for {args.symbol} {args.interval}", file=sys.stderr)
        return 1
    print("time (UTC)        open high low close volume")
    for candle in candles[-args.limit :]:
        print(_format_candle(candle))
    return 0


def _format_candle(candle: Candle) -> str:
    """Format a candle as one line with a readable UTC open time."""
    opened = datetime.fromtimestamp(candle.timestamp / 1000, tz=timezone.utc)
    return (
        f"{opened:%Y-%m-%d %H:%M}  {candle.open} {candle.high} "
        f"{candle.low} {candle.close} {candle.volume}"
    )


def _positive_int(value: str) -> int:
    """Parse a command line value as an integer greater than zero."""
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(f"must be > 0, got {number}")
    return number


if __name__ == "__main__":
    sys.exit(main())
