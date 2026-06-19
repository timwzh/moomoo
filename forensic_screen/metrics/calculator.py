from __future__ import annotations

import re
from typing import Any

import yaml

from forensic_screen.io.moomoo_client import fetch_all_financial_pages
from forensic_screen.models.triggers import (
  DimensionTrigger,
  TriggerDimension,
  TriggerReport,
  UniverseEntry,
)

CANONICAL_PATTERNS: dict[str, list[str]] = {
  "revenue": [r"total revenue", r"operating revenue", r"net sales", r"revenue"],
  "gross_profit": [r"gross profit"],
  "cogs": [r"cost of (goods sold|revenue|sales)", r"cogs"],
  "net_income": [r"net income", r"net profit", r"profit for the period"],
  "pretax_income": [r"income before tax", r"profit before tax", r"pretax"],
  "non_operating_income": [r"non[- ]operating income", r"other income", r"nonoperating"],
  "ebit": [r"operating income", r"ebit", r"income from operations"],
  "inventory": [r"inventor"],
  "accounts_receivable": [r"accounts receivable", r"trade receivable", r"receivable"],
  "total_debt": [r"total debt", r"interest[- ]bearing debt", r"total liabilities.*debt"],
  "total_assets": [r"total assets"],
  "total_equity": [r"total (stockholders|shareholders)?'?s? equity", r"total equity"],
  "current_assets": [r"total current assets", r"current assets"],
  "current_liabilities": [r"total current liabilities", r"current liabilities"],
  "cash": [r"cash and cash equivalents", r"cash & equivalents"],
  "operating_cash_flow": [r"net cash (provided by|from) operating", r"operating cash flow"],
  "capex": [r"capital expenditure", r"purchase of property", r"capex"],
  "roic": [r"roic", r"return on invested capital"],
}


def _match_field(display_name: str, patterns: list[str]) -> bool:
  name = display_name.lower()
  return any(re.search(p, name) for p in patterns)


def resolve_field_ids(structure_list: list[dict]) -> dict[str, int]:
  mapping: dict[str, int] = {}
  for entry in structure_list:
    fid = entry.get("field_id")
    fname = entry.get("display_name") or ""
    if fid is None:
      continue
    for canonical, patterns in CANONICAL_PATTERNS.items():
      if canonical in mapping:
        continue
      if _match_field(fname, patterns):
        mapping[canonical] = int(fid)
  return mapping


def reports_to_series(
  report_list: list[dict],
  field_id: int,
) -> list[tuple[str, float]]:
  rows: list[tuple[str, float]] = []
  for report in report_list:
    period = report.get("date_time_str") or report.get("period_text") or ""
    for item in report.get("item_list") or []:
      if item.get("field_id") == field_id:
        val = item.get("data")
        if val is not None:
          try:
            rows.append((str(period), float(val)))
          except (TypeError, ValueError):
            pass
        break
  rows.sort(key=lambda x: x[0], reverse=True)
  return rows


def load_trigger_config(path: str) -> dict:
  with open(path, "r", encoding="utf-8") as fh:
    return yaml.safe_load(fh) or {}


def _margin(values: list[tuple[str, float]], denom_key: str, num_key: float) -> list[tuple[str, float]]:
  return values


def _pct_change(curr: float, prev: float) -> float:
  if prev == 0:
    return 0.0
  return (curr - prev) / abs(prev) * 100.0


def _pp_delta(curr: float, prev: float) -> float:
  return curr - prev


def evaluate_triggers(
  entry: UniverseEntry,
  *,
  income: dict,
  balance: dict,
  cashflow: dict,
  main_index: dict,
  config: dict,
) -> TriggerReport:
  report = TriggerReport(ticker=entry.ticker, moomoo_code=entry.moomoo_code)
  structure = income.get("structure_list") or balance.get("structure_list") or []
  field_map = resolve_field_ids(structure)
  if balance.get("structure_list"):
    field_map.update({k: v for k, v in resolve_field_ids(balance["structure_list"]).items() if k not in field_map})
  if cashflow.get("structure_list"):
    field_map.update({k: v for k, v in resolve_field_ids(cashflow["structure_list"]).items() if k not in field_map})
  if main_index.get("structure_list"):
    field_map.update({k: v for k, v in resolve_field_ids(main_index["structure_list"]).items() if k not in field_map})

  required = ["revenue", "gross_profit", "net_income"]
  missing = [k for k in required if k not in field_map]
  if missing:
    report.status = "skipped"
    report.skip_reason = f"Missing mapped fields: {', '.join(missing)}"
    return report

  revenue = reports_to_series(income.get("report_list") or [], field_map["revenue"])
  gross_profit = reports_to_series(income.get("report_list") or [], field_map["gross_profit"])
  net_income = reports_to_series(income.get("report_list") or [], field_map["net_income"])

  if len(revenue) < 3 or len(gross_profit) < 3:
    report.status = "skipped"
    report.skip_reason = "Insufficient quarterly history"
    return report

  prof_cfg = config.get("profitability", {})
  margin_drop_pp = float(prof_cfg.get("margin_drop_pp", 3.0))
  consec = int(prof_cfg.get("consecutive_quarters", 2))

  gross_margins = []
  net_margins = []
  for i in range(min(len(revenue), len(gross_profit), len(net_income), 8)):
    rev_val = revenue[i][1]
    if rev_val == 0:
      continue
    gross_margins.append((revenue[i][0], gross_profit[i][1] / rev_val * 100))
    net_margins.append((net_income[i][0], net_income[i][1] / rev_val * 100))

  def consecutive_margin_drop(margins: list[tuple[str, float]], label: str) -> None:
    if len(margins) < consec + 1:
      return
    drops = 0
    for i in range(consec):
      delta = _pp_delta(margins[i][1], margins[i + 1][1])
      if delta <= -margin_drop_pp:
        drops += 1
    if drops >= consec:
      report.triggers.append(
        DimensionTrigger(
          dimension=TriggerDimension.PROFITABILITY,
          metric=label,
          description=f"{label} dropped by >= {margin_drop_pp}pp over {consec} consecutive quarters",
          values={"latest": margins[0][1], "prior": margins[consec][1]},
          periods=[m[0] for m in margins[: consec + 1]],
          threshold=f">= {margin_drop_pp}pp sequential drop",
        )
      )

  consecutive_margin_drop(gross_margins, "gross_margin")
  consecutive_margin_drop(net_margins, "net_margin")

  eff_cfg = config.get("efficiency", {})
  inc_pct = float(eff_cfg.get("dio_or_ar_days_increase_pct", 15.0))

  if "inventory" in field_map and "cogs" in field_map:
    inventory = reports_to_series(balance.get("report_list") or [], field_map["inventory"])
    cogs = reports_to_series(income.get("report_list") or [], field_map["cogs"])
    dio_series = []
    for i in range(min(len(inventory), len(cogs), 6)):
      if cogs[i][1] != 0:
        dio = inventory[i][1] / abs(cogs[i][1]) * 90
        dio_series.append((inventory[i][0], dio))
    if len(dio_series) >= 3:
      growth = _pct_change(dio_series[0][1], dio_series[2][1])
      if growth >= inc_pct:
        report.triggers.append(
          DimensionTrigger(
            dimension=TriggerDimension.EFFICIENCY,
            metric="DIO",
            description=f"Days inventory outstanding expanded {growth:.1f}% over 2 quarters",
            values={"latest_dio": dio_series[0][1], "prior_dio": dio_series[2][1]},
            periods=[dio_series[0][0], dio_series[2][0]],
            threshold=f">= {inc_pct}% increase",
          )
        )

  if "accounts_receivable" in field_map:
    ar = reports_to_series(balance.get("report_list") or [], field_map["accounts_receivable"])
    ar_days = []
    for i in range(min(len(ar), len(revenue), 6)):
      if revenue[i][1] != 0:
        ar_days.append((ar[i][0], ar[i][1] / revenue[i][1] * 90))
    if len(ar_days) >= 3:
      growth = _pct_change(ar_days[0][1], ar_days[2][1])
      if growth >= inc_pct:
        report.triggers.append(
          DimensionTrigger(
            dimension=TriggerDimension.EFFICIENCY,
            metric="AR_days",
            description=f"A/R days expanded {growth:.1f}% over 2 quarters",
            values={"latest_ar_days": ar_days[0][1], "prior_ar_days": ar_days[2][1]},
            periods=[ar_days[0][0], ar_days[2][0]],
            threshold=f">= {inc_pct}% increase",
          )
        )

  roic_cfg = config.get("roic", {})
  peak_min = float(roic_cfg.get("historical_peak_min", 15.0))
  decline_pp = float(roic_cfg.get("decline_from_peak_pp", 5.0))
  lookback = int(roic_cfg.get("lookback_quarters", 4))

  roic_series: list[tuple[str, float]] = []
  if "roic" in field_map:
    roic_series = reports_to_series(main_index.get("report_list") or [], field_map["roic"])
  elif all(k in field_map for k in ("ebit", "total_debt", "total_equity", "cash")):
    ebit = reports_to_series(income.get("report_list") or [], field_map["ebit"])
    debt = reports_to_series(balance.get("report_list") or [], field_map["total_debt"])
    equity = reports_to_series(balance.get("report_list") or [], field_map["total_equity"])
    cash = reports_to_series(balance.get("report_list") or [], field_map["cash"])
    for i in range(min(len(ebit), len(debt), len(equity), len(cash), lookback + 2)):
      ic = debt[i][1] + equity[i][1] - cash[i][1]
      if ic > 0:
        nopat = ebit[i][1] * 0.79
        roic_series.append((ebit[i][0], nopat / ic * 100))

  if roic_series:
    window = roic_series[:lookback]
    peak = max(v for _, v in window) if window else 0
    latest = roic_series[0][1]
    if peak >= peak_min and latest <= peak - decline_pp:
      report.triggers.append(
        DimensionTrigger(
          dimension=TriggerDimension.ROIC,
          metric="ROIC",
          description=f"ROIC inflected down from peak {peak:.1f}% to {latest:.1f}%",
          values={"peak": peak, "latest": latest},
          periods=[roic_series[0][0]],
          threshold=f"peak>{peak_min}%, drop>={decline_pp}pp",
        )
      )

  cf_cfg = config.get("cash_flow", {})
  divergence_ratio = float(cf_cfg.get("ocf_ni_divergence_ratio", -0.25))
  if "operating_cash_flow" in field_map:
    ocf = reports_to_series(cashflow.get("report_list") or [], field_map["operating_cash_flow"])
    if ocf and net_income:
      ni_val = net_income[0][1]
      ocf_val = ocf[0][1]
      if ni_val > 0:
        ratio = (ocf_val - ni_val) / abs(ni_val)
        if ratio <= divergence_ratio:
          report.triggers.append(
            DimensionTrigger(
              dimension=TriggerDimension.CASH_FLOW,
              metric="OCF_vs_NI",
              description=f"Operating cash flow diverges negatively from net income (ratio={ratio:.2f})",
              values={"ocf": ocf_val, "net_income": ni_val, "ratio": ratio},
              periods=[ocf[0][0], net_income[0][0]],
              threshold=f"ratio <= {divergence_ratio}",
            )
          )

  eq_cfg = config.get("earnings_quality", {})
  share_threshold = float(eq_cfg.get("non_operating_pretax_share", 0.20))
  if "pretax_income" in field_map and "non_operating_income" in field_map:
    pretax = reports_to_series(income.get("report_list") or [], field_map["pretax_income"])
    non_op = reports_to_series(income.get("report_list") or [], field_map["non_operating_income"])
    if pretax and non_op and pretax[0][1] != 0:
      share = abs(non_op[0][1]) / abs(pretax[0][1])
      if share >= share_threshold:
        report.triggers.append(
          DimensionTrigger(
            dimension=TriggerDimension.EARNINGS_QUALITY,
            metric="non_operating_share",
            description=f"Non-operating income is {share:.0%} of pre-tax income",
            values={"share": share, "non_operating": non_op[0][1], "pretax": pretax[0][1]},
            periods=[pretax[0][0]],
            threshold=f">= {share_threshold:.0%}",
          )
        )

  debt_cfg = config.get("debt", {})
  debt_max = float(debt_cfg.get("debt_to_assets_max", 0.40))
  if "total_debt" in field_map and "total_assets" in field_map:
    debt = reports_to_series(balance.get("report_list") or [], field_map["total_debt"])
    assets = reports_to_series(balance.get("report_list") or [], field_map["total_assets"])
    if debt and assets and assets[0][1] != 0:
      ratio = debt[0][1] / assets[0][1]
      if ratio <= debt_max:
        report.triggers.append(
          DimensionTrigger(
            dimension=TriggerDimension.DEBT,
            metric="debt_to_assets",
            description=f"Nominal leverage appears safe ({ratio:.0%}) — off-balance sheet verification required",
            values={"debt_to_assets": ratio},
            periods=[debt[0][0]],
            threshold=f"<= {debt_max:.0%}",
          )
        )

  report.status = "flagged" if report.triggers else "clean"
  return report


def run_quantitative_screen(
  entries: list[UniverseEntry],
  run_id: str,
  *,
  triggers_config_path: str,
) -> dict[str, TriggerReport]:
  config = load_trigger_config(triggers_config_path)
  results: dict[str, TriggerReport] = {}

  from forensic_screen.io.moomoo_client import MoomooQuoteSession

  with MoomooQuoteSession() as session:
    for i, entry in enumerate(entries, start=1):
      try:
        income = fetch_all_financial_pages(entry.moomoo_code, statement_type=1, session=session)
        balance = fetch_all_financial_pages(entry.moomoo_code, statement_type=2, session=session)
        cashflow = fetch_all_financial_pages(entry.moomoo_code, statement_type=3, session=session)
        main_index = fetch_all_financial_pages(entry.moomoo_code, statement_type=4, session=session)
        report = evaluate_triggers(
          entry,
          income=income,
          balance=balance,
          cashflow=cashflow,
          main_index=main_index,
          config=config,
        )
      except Exception as exc:
        report = TriggerReport(
          ticker=entry.ticker,
          moomoo_code=entry.moomoo_code,
          status="skipped",
          skip_reason=str(exc),
        )
      results[entry.ticker] = report
      from forensic_screen.io.cache import subdir, ticker_slug, write_json

      write_json(
        subdir(run_id, "triggers") / f"{ticker_slug(entry.moomoo_code)}.json",
        report.model_dump(),
      )
      if i % 10 == 0:
        print(f"  screened {i}/{len(entries)}", flush=True)
  return results
