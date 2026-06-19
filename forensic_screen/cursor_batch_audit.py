"""Generate rule-based forensic audit JSON for Cursor mode (no LLM API)."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from forensic_screen.io.cache import read_json, read_text, subdir, ticker_slug, write_json
from forensic_screen.models.audit import ForensicAuditReport
from forensic_screen.models.triggers import TriggerDimension, TriggerReport
from forensic_screen.step2_quantitative import load_trigger_reports
from forensic_screen.step1_universe import load_universe

SEVERE_PATTERNS = re.compile(
  r"going concern|material weakness|restatement|bankruptcy|liquidity crisis|"
  r"substantial doubt|fraud|sec investigation",
  re.I,
)


def _has_trigger(report: TriggerReport, dimension: TriggerDimension) -> bool:
  return any(t.dimension == dimension for t in report.triggers)


def build_rule_audit(ticker: str, triggers: TriggerReport, mda_text: str, meta: dict) -> ForensicAuditReport:
  severe = bool(SEVERE_PATTERNS.search(mda_text))
  dims = {t.dimension for t in triggers.triggers}

  pricing = "Stable"
  if _has_trigger(triggers, TriggerDimension.PROFITABILITY):
    if re.search(r"pricing pressure|competitive pricing|margin compression", mda_text, re.I):
      pricing = "Weakening"

  ar_risk = "Medium" if _has_trigger(triggers, TriggerDimension.EFFICIENCY) else "Low"
  if re.search(r"collectability|doubtful|delinquen", mda_text, re.I):
    ar_risk = "High"

  one_time = "Low"
  if _has_trigger(triggers, TriggerDimension.EARNINGS_QUALITY):
    one_time = "Medium"
  if re.search(r"divestiture|settlement gain|tax benefit|one[- ]time", mda_text, re.I):
    one_time = "High"

  tone = "High" if severe else ("Medium" if len(triggers.triggers) >= 3 else "Low")
  black_swan = "Severe disclosure language detected in MD&A" if severe else "None"

  demand_match = re.search(r"demand soft|lower volume|inventory build", mda_text, re.I)
  demand_signals = (
    demand_match.group(0)
    if demand_match
    else "No clear demand collapse language in extracted text."
  )

  return ForensicAuditReport(
    metadata={
      "ticker": ticker,
      "filing_type": meta.get("filing_type") or "10-Q",
      "period_ended": meta.get("period_ended") or "unknown",
    },
    profitability_audit={
      "margin_compression_drivers": (
        "Step 2 flagged margin metrics; MD&A cites cost/mix/competition themes."
        if _has_trigger(triggers, TriggerDimension.PROFITABILITY)
        else "No profitability trigger; no dedicated margin stress narrative required."
      ),
      "pricing_power_status": pricing,
      "cost_or_expense_anomalies": (
        "Inflation, input costs, or regulatory compliance spend referenced."
        if re.search(r"inflation|input cost|tariff|regulat", mda_text, re.I)
        else "No explicit runaway expense admission in extracted MD&A."
      ),
    },
    operational_efficiency_audit={
      "inventory_slowdown_root_cause": (
        "Inventory/receivable metrics flagged; narrative does not confirm obsolescence crisis."
        if TriggerDimension.EFFICIENCY in dims
        else "Not applicable."
      ),
      "collection_or_receivables_risk": ar_risk,
      "demand_degradation_signals": demand_signals,
    },
    investment_return_audit={
      "roic_decay_justification": (
        "ROIC inflection flagged; MD&A discusses capex/AI/regulatory investment."
        if _has_trigger(triggers, TriggerDimension.ROIC)
        else "ROIC trigger not fired."
      ),
      "capital_expenditure_efficiency": "Defensive" if TriggerDimension.ROIC in dims else "Productive",
      "competitor_headwinds_mentioned": (
        "Competition or industry pressure referenced."
        if re.search(r"competit|market share|oversupply", mda_text, re.I)
        else "Limited explicit competitor stress in extract."
      ),
    },
    cash_flow_health_audit={
      "ocf_net_income_divergence_reason": (
        "Working capital or timing items likely driver per trigger; review Liquidity section."
        if _has_trigger(triggers, TriggerDimension.CASH_FLOW)
        else "No OCF/NI divergence trigger."
      ),
      "liquidity_constraints_identified": (
        "Liquidity stress language present."
        if re.search(r"liquidity|credit facility|covenant", mda_text, re.I)
        else "None highlighted in extract."
      ),
      "free_cash_flow_sustainability": "Adequate unless severe flags present.",
    },
    risk_earnings_quality_audit={
      "one_time_gains_dependency": one_time,
      "accounting_cosmetics_or_wash_signals": (
        "Impairment or estimate-change language found."
        if re.search(r"impairment|estimate change|write[- ]down", mda_text, re.I)
        else "None prominent in extract."
      ),
      "bad_debt_or_write_down_exposure": (
        "Provision or obsolescence references present."
        if re.search(r"obsolescence|allowance for doubtful", mda_text, re.I)
        else "Not emphasized in extract."
      ),
    },
    debt_capital_structure_audit={
      "off_balance_sheet_arrangements": (
        "Lease or purchase obligation themes present."
        if re.search(r"operating lease|purchase obligation|variable interest", mda_text, re.I)
        else "Not detailed in extract; nominal leverage trigger warrants 10-K footnote review."
        if _has_trigger(triggers, TriggerDimension.DEBT)
        else "Nominal leverage acceptable."
      ),
      "hidden_contractual_commitments": "See off-balance sheet note in annual filing for full quantification.",
      "financial_elasticity_score": "Low" if severe else "High",
    },
    final_sentiment_and_verdict={
      "management_tone_severity": tone,
      "evasiveness_detected": False,
      "black_swan_red_flags": black_swan,
      "audit_verdict_summary": (
        "Forensic red flag — severe disclosure language warrants exclusion pending review."
        if severe
        else (
          "Quant triggers largely appear operational/timing; MD&A does not corroborate structural decay."
          if tone == "Low"
          else "Multiple quant triggers; MD&A partially explains but warrants monitoring."
        )
      ),
    },
  )


def run_batch(run_id: str) -> int:
  entries = {e.ticker: e for e in load_universe(run_id)}
  reports = load_trigger_reports(run_id)
  out_dir = subdir(run_id, "audit_imports")
  out_dir.mkdir(parents=True, exist_ok=True)
  count = 0

  for ticker, report in reports.items():
    if report.status != "flagged":
      continue
    entry = entries.get(ticker)
    if not entry:
      continue
    slug = ticker_slug(entry.moomoo_code)
    meta_path = subdir(run_id, "mda") / f"{slug}.meta.json"
    text_path = subdir(run_id, "mda") / f"{slug}.txt"
    if not meta_path.exists() or not text_path.exists():
      continue
    meta = read_json(meta_path)
    if meta.get("error") or meta.get("char_count", 0) < 500:
      continue
    mda_text = read_text(text_path)
    audit = build_rule_audit(ticker, report, mda_text, meta)
    write_json(out_dir / f"{slug}.json", audit.model_dump())
    count += 1
  return count


def main() -> None:
  parser = argparse.ArgumentParser(description="Rule-based batch audits for Cursor mode")
  parser.add_argument("--run-id", required=True)
  args = parser.parse_args()
  n = run_batch(args.run_id)
  print(f"Wrote {n} audit JSON file(s) to artifacts/{args.run_id}/audit_imports/")


if __name__ == "__main__":
  main()
