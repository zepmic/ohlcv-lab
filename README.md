# ohlcv-lab

A small Python toolkit for crypto OHLCV data. The plan is to pull candles from public exchange APIs, store them locally, compute indicators on them, and browse the result in a dashboard.

It only deals with analysis and backtesting data. There is no trading code, and it never needs an API key with trading rights.

The project is at an early stage. So far there is the package skeleton, a config module, a logging setup, the `Candle` data model, an HTTP client wrapper, and SQLite storage for candles.

## Setup

```bash
pip install -e ".[dev]"
```

## Tests

```bash
python -m pytest -q
```

## Layout

- `src/ohlcv_lab/` holds the package code (src layout)
- `tests/` holds the pytest tests

## Command line

After installing the package, `ohlcv-lab` has three subcommands. `fetch` downloads candles for a symbol from Binance and stores them, `show` prints the newest stored candles with their open time in UTC, and `indicators` prints a table of indicator values for them.

```bash
ohlcv-lab fetch --symbol BTC/USDT --interval 1h --limit 500
ohlcv-lab fetch --symbol BTC/USDT --interval 1h --since 2024-01-01
ohlcv-lab show BTC/USDT --interval 1h --limit 20
ohlcv-lab indicators BTC/USDT --interval 1h --indicator rsi --indicator macd
```

With `--since`, `fetch` loads every candle from that ISO 8601 date or time up to now, using as many requests as needed. A value without an offset is read as UTC. It cannot be combined with `--limit`.

While `fetch --since` runs in a terminal, a line on stderr shows how many candles have arrived and the open time of the newest one. It is left out when stderr is redirected.

If a command fails because of the network, Binance or the database, it prints one `error:` line on stderr and exits with code 1. For a rejected request the line includes the HTTP status and the message from Binance. Invalid arguments exit with code 2, and stopping a command with Ctrl+C exits with code 130.

`--interval` defaults to `1h`. `--limit` defaults to 500 for `fetch`, which takes at most 1000, and to 20 for `show` and `indicators`. All commands use `data/candles.db` unless `--db` names another file. `python -m ohlcv_lab.cli` works the same way as `ohlcv-lab`.

`indicators` shows the open time, the close and one column per indicator value. Choose indicators with `--indicator`, using the names listed under [Indicators](#indicators). The option can be repeated and defaults to `sma`, `ema` and `rsi`. `sma` and `ema` use a period of 20, `rsi` uses 14, and the others use their function defaults, except that `rolling_volatility` is annualized according to `--interval`. Values are computed from all stored candles before the table is cut to `--limit` rows, and `-` marks a value that is not defined yet.

## Logging

Call `configure_logging()` from `ohlcv_lab.logging_setup` to set up a unified log format on the root logger. The log level defaults to `INFO` and can be overridden with the `OHLCV_LAB_LOG_LEVEL` environment variable (e.g. `DEBUG`, `WARNING`).

## Data model

`Candle` in `ohlcv_lab.models` represents a single OHLCV candle (timestamp, open, high, low, close, volume). It validates its values on creation and raises `InvalidCandleError` for negative or inconsistent data, for example when `high` is below `low` or a price is not positive.

## HTTP client

`ohlcv_lab.http_client` wraps `requests` for GET requests. `build_session()` returns a `requests.Session` that retries failed requests with exponential backoff on connection errors and on `418`/`429`/`5xx` responses, and honors a `Retry-After` header when the server sends one. `get(url)` uses such a session with a default timeout of 10 seconds and raises for HTTP error status codes.

## Binance klines

`ohlcv_lab.binance` fetches candles from the public Binance klines endpoint. `fetch_klines(symbol, interval, limit=500)` returns up to `limit` candles and accepts optional `start_time`/`end_time` bounds in milliseconds since the epoch.

Binance caps a single response at 1000 candles, so a longer time range needs more than one request. `fetch_klines_range(symbol, interval, start_time, end_time)` covers this by paginating automatically, starting each new request right after the last candle of the previous one until `end_time` is reached.

`fetch_price(symbol)` fetches the current price for a symbol from the Binance ticker endpoint.

## Price providers

`ohlcv_lab.providers.PriceProvider` describes the shared interface for fetching the current price of a symbol. `ohlcv_lab.binance.fetch_price` and `ohlcv_lab.coingecko.fetch_price` both implement it, so either can be used as the price source for a given symbol.

`ohlcv_lab.coingecko` fetches prices from the public CoinGecko simple price endpoint. `fetch_price(symbol)` accepts a "BASE/QUOTE" symbol such as `"BTC/USD"`, defaults the quote currency to USD when omitted, and translates the base currency to the CoinGecko coin id it expects.

## Storage

`ohlcv_lab.storage` stores candles in a SQLite database. `connect(path)` opens a connection to the database file and brings its schema up to date. `upsert_candles(connection, symbol, interval, candles)` inserts a list of candles, identifying each row by `(symbol, interval, timestamp)`. Fetching the same candle again updates the existing row in place instead of creating a duplicate. `fetch_candles(connection, symbol, interval, start_time=0, end_time=...)` returns the stored candles for a symbol and interval, ordered by timestamp, optionally narrowed to a timestamp range in milliseconds since the epoch.

`find_gaps(connection, symbol, interval, interval_ms, start_time=0, end_time=...)` compares consecutive stored candles against the expected spacing `interval_ms` and returns a list of `(gap_start, gap_end)` timestamp pairs, each marking a run of one or more missing candles between two stored ones.

Schema changes are tracked as a list of migrations in `MIGRATIONS`, each one the SQL for a single schema version. `connect(path)` applies any migrations after the version recorded in a `schema_version` table, so an existing database is brought up to date instead of rebuilt. `migrate(connection)` does this directly on an open connection and is a no-op if the schema is already current.

## Incremental sync

`ohlcv_lab.sync.sync_missing_candles(connection, symbol, interval, interval_ms, start_time, end_time, fetch_range)` reloads only the candles missing from storage for a time range, instead of re-fetching everything. It works out what's missing, a leading range before the first stored candle, the gaps `find_gaps` reports, and a trailing range after the last stored candle, then calls `fetch_range` once per missing range, for example `ohlcv_lab.binance.fetch_klines_range`. The fetched candles are stored and also returned; candles already in storage are left untouched.

## Export

`ohlcv_lab.export` writes a list of candles to a file. `export_candles_to_csv(candles, path)` writes them to a CSV file with a header row (`timestamp, open, high, low, close, volume`). `export_candles_to_parquet(candles, path)` writes them to a Parquet file with the same columns.

## Indicators

`ohlcv_lab.indicators` computes indicators from a list of candles. `sma(candles, period)` and `ema(candles, period)` each return a list of the same length as `candles`, one value per candle in the same order. The first `period - 1` entries are `None` because there are not yet enough candles to average. `ema` seeds its first value with the simple moving average of the first `period` closes and then smooths each later close with the standard factor `2 / (period + 1)`.

`rsi(candles, period)` computes the relative strength index of closing prices using Wilder's smoothing method. It returns a list of the same length as `candles`; the first `period` entries are `None` because at least `period` price changes are needed to seed the average gain and loss, after which each value is smoothed with the next price change.

`macd(candles, fast_period=12, slow_period=26, signal_period=9)` computes the moving average convergence divergence of closing prices. It returns three lists of the same length as `candles`: the MACD line (the fast EMA minus the slow EMA of closes), the signal line (the EMA of the MACD line), and the histogram (the MACD line minus the signal line). Entries are `None` wherever the underlying EMA is not yet defined.

`bollinger_bands(candles, period=20, num_std=2.0)` computes Bollinger Bands on closing prices. It returns three lists of the same length as `candles`: the middle band (the simple moving average over `period` candles), the upper band, and the lower band (the middle band plus or minus `num_std` standard deviations of closes over the same window). Entries are `None` wherever the underlying simple moving average is not yet defined.

`atr(candles, period=14)` computes the average true range. The true range of a candle is the largest of its high minus low and the distances from the previous close to its high and low; the first candle uses high minus low. The result is smoothed with Wilder's method and has one value per candle, with the first `period - 1` entries set to `None`.

`rolling_volatility(candles, period=30, periods_per_year=365)` computes annualized rolling volatility. It takes the log returns between consecutive closes, the sample standard deviation of the last `period` returns, and scales it by the square root of `periods_per_year` (365 for daily candles). The result has one value per candle, with the first `period` entries set to `None`.

`simple_returns(candles)` and `log_returns(candles)` give the change between consecutive closes, as `close / previous_close - 1` and `ln(close / previous_close)`. Both return one value per candle, with the first entry set to `None`.

`compute_indicator(name, candles, **params)` calculates an indicator by name, for example `compute_indicator("rsi", candles, period=14)`. The names are the keys of `INDICATORS`: `sma`, `ema`, `rsi`, `macd`, `bollinger_bands`, `atr`, `rolling_volatility`, `simple_returns` and `log_returns`. Keyword arguments go to the indicator function and the result is what that function returns. An unknown name raises `UnknownIndicatorError`.

## Aave risk

A small module for looking at lending market risk the way Aave v3 does it. It only reads data. Nothing here sends a transaction or needs a wallet.

`ohlcv_lab.aave` has the math. `utilization(total_supplied, total_borrowed)` is the borrowed share of a pool. `borrow_rate(u, model)` and `supply_rate(u, model)` follow the two slope rate model of a `RateModel` (base rate, slope 1, slope 2, optimal utilization, reserve factor). `health_factor(position, reserves)` is the sum of collateral times liquidation threshold divided by debt, and a position below 1 can be liquidated. `liquidation_price(position, reserves, symbol)` gives the price of one collateral asset at which the health factor hits 1.

`ohlcv_lab.subgraph` loads `Reserve` and `Position` objects from an Aave v3 subgraph. Set `AAVE_SUBGRAPH_URL` to the endpoint, which needs an API key from The Graph. `fetch_reserves()` returns the reserves by symbol and `fetch_positions(max_users)` returns a sample of borrowers. The field names follow the Aave v3 subgraph schema, but I have not run this against a live endpoint yet.

`ohlcv_lab.stress` revalues positions after a price fall. `stress_test(positions, reserves, ["WETH", "wstETH"], 0.30)` cuts those prices by 30 % and returns how many positions can be liquidated, how much debt that is, and how much debt is no longer covered by collateral. `stress_curve` does this for a list of drops. Partial liquidations (close factor), the liquidation bonus and e-mode are not modelled.

`notebooks/aave_risk.ipynb` runs all of it: rates per reserve, the health factor distribution, the ETH minus 30 % test, and how often ETH really fell 30 % within a month, using the Binance candles from this repo. Without a subgraph URL it uses `examples/aave_sample.json`, which is made up data (`examples/make_sample_data.py` writes it). Install the extra packages with

```bash
pip install -e ".[notebook]"
```

## Exceptions

`ohlcv_lab.exceptions` defines the custom exception types raised across the package. `OhlcvLabError` is the common base class. `InvalidCandleError` is raised by `Candle` for invalid data, `UnsupportedSymbolError` and `UnsupportedIntervalError` are raised by the Binance and CoinGecko clients for symbols or intervals they do not recognize, and `NoPriceDataError` is raised when a provider's response does not contain the requested price. Each of these also subclasses `ValueError`, so existing code that catches `ValueError` keeps working.
