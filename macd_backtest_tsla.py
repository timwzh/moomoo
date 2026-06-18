#!/usr/bin/env python3
"""
MACD strategy backtest on US.TSLA (golden cross buy, death cross sell).
If backtest passes criteria, place paper-trading buy order for US.AAPL.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

import backtrader as bt
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

SKILL_SCRIPTS = os.path.normpath(
    os.path.expanduser("~/.cursor/skills/moomooapi/scripts")
)
sys.path.insert(0, SKILL_SCRIPTS)

from common import (  # noqa: E402
    AuType,
    KLType,
    RET_OK,
    check_ret,
    create_quote_context,
    safe_close,
)

BACKTEST_CODE = "US.TSLA"
TRADE_CODE = "US.AAPL"
TRADE_QTY = 100
INITIAL_CASH = 100_000.0
COMMISSION = 0.001  # 0.1% per side


class MacdCrossStrategy(bt.Strategy):
  params = dict(fast=12, slow=26, signal=9)

  def __init__(self):
    self.macd = bt.indicators.MACD(
      self.data.close,
      period_me1=self.p.fast,
      period_me2=self.p.slow,
      period_signal=self.p.signal,
    )
    self.cross = bt.indicators.CrossOver(self.macd.macd, self.macd.signal)
    self.trade_count = 0

  def next(self):
    if not self.position:
      if self.cross > 0:
        self.buy()
    elif self.cross < 0:
      self.close()

  def notify_order(self, order):
    if order.status == order.Completed:
      self.trade_count += 1


def fetch_daily_klines(code: str, start: str, end: str) -> pd.DataFrame:
  ctx = None
  try:
    ctx = create_quote_context()
    page_size = 1000
    ret, data, page_key = ctx.request_history_kline(
      code,
      start=start,
      end=end,
      ktype=KLType.K_DAY,
      autype=AuType.QFQ,
      max_count=page_size,
    )
    check_ret(ret, data, ctx, "Get historical kline")
    all_data = data
    while page_key is not None:
      ret, data, page_key = ctx.request_history_kline(
        code,
        start=start,
        end=end,
        ktype=KLType.K_DAY,
        autype=AuType.QFQ,
        max_count=page_size,
        page_req_key=page_key,
      )
      check_ret(ret, data, ctx, "Get historical kline (page)")
      if data is not None and len(data) > 0:
        all_data = pd.concat([all_data, data], ignore_index=True)
    df = all_data.copy()
    df["datetime"] = pd.to_datetime(df["time_key"])
    df = df.sort_values("datetime").drop_duplicates("datetime")
    df = df.set_index("datetime")
    for col in ("open", "high", "low", "close", "volume"):
      df[col] = pd.to_numeric(df[col], errors="coerce")
    return df[["open", "high", "low", "close", "volume"]].dropna()
  finally:
    safe_close(ctx)


def run_backtest(df: pd.DataFrame) -> dict:
  cerebro = bt.Cerebro()
  data = bt.feeds.PandasData(dataname=df)
  cerebro.adddata(data)
  cerebro.addstrategy(MacdCrossStrategy)
  cerebro.broker.setcash(INITIAL_CASH)
  cerebro.broker.setcommission(commission=COMMISSION)
  cerebro.addanalyzer(bt.analyzers.Returns, _name="returns")
  cerebro.addanalyzer(bt.analyzers.DrawDown, _name="drawdown")
  cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name="sharpe", riskfreerate=0.02)

  start_value = cerebro.broker.getvalue()
  results = cerebro.run()
  end_value = cerebro.broker.getvalue()
  strat = results[0]

  first_close = float(df["close"].iloc[0])
  last_close = float(df["close"].iloc[-1])
  buy_hold_return = (last_close / first_close - 1.0) * 100.0
  total_return = (end_value / start_value - 1.0) * 100.0

  dd = strat.analyzers.drawdown.get_analysis()
  max_dd = float(dd.get("max", {}).get("drawdown", 0.0) or 0.0)
  sharpe = strat.analyzers.sharpe.get_analysis().get("sharperatio")
  sharpe = float(sharpe) if sharpe is not None else 0.0

  chart_path = os.path.join(os.path.dirname(__file__), "macd_tsla_backtest.png")
  try:
    fig = cerebro.plot(style="candlestick", iplot=False)[0][0]
    fig.savefig(chart_path, dpi=120, bbox_inches="tight")
    plt.close("all")
  except Exception:
    chart_path = ""

  passed = total_return > 0 and buy_hold_return > -100 and strat.trade_count >= 2

  return {
    "code": BACKTEST_CODE,
    "bars": len(df),
    "start": str(df.index[0].date()),
    "end": str(df.index[-1].date()),
    "initial_cash": start_value,
    "final_value": round(end_value, 2),
    "total_return_pct": round(total_return, 2),
    "buy_hold_return_pct": round(buy_hold_return, 2),
    "max_drawdown_pct": round(max_dd, 2),
    "sharpe_ratio": round(sharpe, 3),
    "round_trips": strat.trade_count,
    "passed": passed,
    "chart": chart_path,
  }


def get_snapshot_price(code: str) -> float:
  from common import check_ret, create_quote_context, is_empty, safe_close, safe_float, safe_get

  ctx = None
  try:
    ctx = create_quote_context()
    ret, data = ctx.get_market_snapshot([code])
    check_ret(ret, data, ctx, "get market snapshot")
    if is_empty(data):
      raise RuntimeError(f"No snapshot data for {code}")
    row = data.iloc[0] if hasattr(data, "iloc") else data[0]
    price = safe_float(safe_get(row, "last_price", default=0))
    if not price:
      raise RuntimeError(f"Invalid snapshot price for {code}")
    return price
  finally:
    safe_close(ctx)


def place_paper_buy(code: str, qty: int, price: float) -> dict:
  script = os.path.join(SKILL_SCRIPTS, "trade", "place_order.py")
  proc = subprocess.run(
    [
      sys.executable,
      script,
      "--code",
      code,
      "--side",
      "BUY",
      "--quantity",
      str(qty),
      "--price",
      f"{price:.2f}",
      "--trd-env",
      "SIMULATE",
      "--json",
    ],
    capture_output=True,
    text=True,
  )
  output = proc.stdout.strip() or proc.stderr.strip()
  try:
    return {"exit_code": proc.returncode, "result": json.loads(output)}
  except json.JSONDecodeError:
    return {"exit_code": proc.returncode, "raw": output}


def main():
  parser = argparse.ArgumentParser(description="MACD backtest TSLA + optional AAPL paper buy")
  parser.add_argument("--years", type=int, default=3, help="Backtest lookback years")
  parser.add_argument("--dry-run", action="store_true", help="Backtest only, never place order")
  args = parser.parse_args()

  end_dt = datetime.now()
  start_dt = end_dt - timedelta(days=365 * args.years)
  start = start_dt.strftime("%Y-%m-%d")
  end = end_dt.strftime("%Y-%m-%d")

  print(f"Fetching {BACKTEST_CODE} daily klines: {start} ~ {end} ...")
  df = fetch_daily_klines(BACKTEST_CODE, start, end)
  if len(df) < 50:
    print(f"Insufficient data ({len(df)} bars). Abort.")
    sys.exit(1)

  print(f"Running MACD backtest on {len(df)} bars ...")
  result = run_backtest(df)

  print("\n" + "=" * 60)
  print("MACD Backtest Result (US.TSLA)")
  print("=" * 60)
  print(f"  Period       : {result['start']} ~ {result['end']} ({result['bars']} bars)")
  print(f"  Initial cash : ${result['initial_cash']:,.2f}")
  print(f"  Final value  : ${result['final_value']:,.2f}")
  print(f"  Strategy ret : {result['total_return_pct']:+.2f}%")
  print(f"  Buy & hold   : {result['buy_hold_return_pct']:+.2f}%")
  print(f"  Max drawdown : {result['max_drawdown_pct']:.2f}%")
  print(f"  Sharpe ratio : {result['sharpe_ratio']:.3f}")
  print(f"  Completed orders: {result['round_trips']}")
  print(f"  Chart saved  : {result['chart']}")
  print(f"  PASS criteria: total return > 0 and >= 2 completed orders")
  print(f"  Result       : {'PASS' if result['passed'] else 'FAIL'}")
  print("=" * 60)

  if not result["passed"]:
    print("\nBacktest did not pass. Skipping paper trade.")
    sys.exit(2)

  if args.dry_run:
    print("\nDry-run mode: backtest passed, order not placed.")
    sys.exit(0)

  print(f"\nBacktest passed. Placing paper BUY {TRADE_QTY} x {TRADE_CODE} ...")
  price = get_snapshot_price(TRADE_CODE)
  print(f"  Reference price (last): ${price:.2f}")
  order = place_paper_buy(TRADE_CODE, TRADE_QTY, price)
  print(json.dumps(order, indent=2, ensure_ascii=False))
  if order.get("exit_code", 1) != 0:
    sys.exit(3)
  print(f"\nPaper order submitted: BUY {TRADE_QTY} {TRADE_CODE} @ ${price:.2f} (SIMULATE)")


if __name__ == "__main__":
  main()
