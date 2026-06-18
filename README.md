# moomoo MACD Backtest

MACD golden-cross / death-cross strategy backtest for US equities using the [moomoo OpenAPI](https://openapi.moomoo.com/) Python SDK and [backtrader](https://www.backtrader.com/).

## Features

- Fetches historical daily K-line data from moomoo OpenD (`request_history_kline`)
- MACD(12, 26, 9): buy on golden cross, sell on death cross
- Backtests with backtrader (headless; saves chart to PNG)
- Optional paper-trading order via moomoo API when backtest passes

## Prerequisites

- moomoo OpenD running locally (`127.0.0.1:11111`)
- Python packages: `moomoo-api`, `backtrader`, `pandas`, `matplotlib`

## Usage

```bash
# Backtest only (no order)
python3 macd_backtest_tsla.py --dry-run

# Backtest TSLA (3 years); place SIMULATE buy if criteria pass
python3 macd_backtest_tsla.py

# Custom lookback
python3 macd_backtest_tsla.py --years 5
```

## Pass criteria

- Strategy total return > 0%
- At least 2 completed orders in the backtest period

When passed, the script submits a paper-trading limit buy for `US.AAPL` (configurable in script).

## Output

- Console summary: returns, drawdown, Sharpe, buy-and-hold comparison
- Chart: `macd_tsla_backtest.png`

## Author

timwzh — weizhihang19@gmail.com
