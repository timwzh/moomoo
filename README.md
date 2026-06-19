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

## Forensic Equity Screening Pipeline

Quantitative + MD&A forensic audit pipeline in `forensic_screen/`.

### Prerequisites

- moomoo OpenD running locally for Steps 1–2 (`127.0.0.1:11111`)
- Python packages: see `requirements.txt`
- Environment variables (copy `.env.example` → `.env`):
  - `EDGAR_IDENTITY` — email for SEC fair access (edgartools)
  - `LLM_PROVIDER` — Step 4 backend: `cursor` (default, no API key), `ollama`, `openai`, or `anthropic`

### Step 4 without an API key (Cursor mode)

Default provider is **`cursor`**: the pipeline exports ready-to-paste audit prompts; you run them in this Cursor chat and save the JSON back.

```bash
# Steps 1–4: exports prompts under artifacts/{run_id}/audit_prompts/
python -m forensic_screen.pipeline run \
  --universe tickers --tickers AAPL \
  --llm-provider cursor

# 1. Open artifacts/{run_id}/audit_prompts/US_AAPL.md in Cursor chat
# 2. Copy the prompt, get JSON-only response, save to:
#    artifacts/{run_id}/audit_imports/US_AAPL.json

# Import audits and finish Step 5
python -m forensic_screen.pipeline import-audits --run-id YOUR_RUN_ID --continue-step5
```

### Local LLM via Ollama (free, no cloud API)

```bash
ollama pull llama3.2
python -m forensic_screen.pipeline run \
  --universe tickers --tickers AAPL \
  --llm-provider ollama
```

Set `OLLAMA_MODEL` in `.env` if you prefer a different model.

### Install

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in keys
```

### Usage

```bash
# Pilot run on inline tickers (Steps 1–2 only, no LLM cost)
python -m forensic_screen.pipeline run \
  --universe tickers \
  --tickers AAPL,MSFT,NVDA \
  --dry-run

# Full run with moomoo V2 screener (default)
python -m forensic_screen.pipeline run \
  --universe screener \
  --screener-config forensic_screen/config/screener_us_default.json

# Watchlist file
python -m forensic_screen.pipeline run \
  --universe watchlist \
  --watchlist forensic_screen/config/watchlist.example.txt

# S&P 500 universe
python -m forensic_screen.pipeline run --universe sp500

# Resume from Step 3 on an existing run
python -m forensic_screen.pipeline run --from-step 3 --run-id 20260618-120000
```

Artifacts are written to `artifacts/{run_id}/` (universe, triggers, mda, audits, final_buy_pool.json, summary.md).

Thresholds are configurable in `forensic_screen/config/triggers.yaml`.

## Author

timwzh — weizhihang19@gmail.com
