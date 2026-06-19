from __future__ import annotations

from dataclasses import dataclass

from forensic_screen.io.cache import read_json, run_dir, write_json, write_text
from forensic_screen.models.audit import ForensicAuditReport
from forensic_screen.models.triggers import TriggerReport
from forensic_screen.step1_universe import load_universe
from forensic_screen.step2_quantitative import load_trigger_reports
from forensic_screen.step4_llm_audit import load_audits


def is_purged(audit: ForensicAuditReport) -> tuple[bool, str]:
  verdict = audit.final_sentiment_and_verdict
  flags = verdict.black_swan_red_flags.strip().lower()
  if flags and flags not in ("", "none"):
    return True, "black_swan_red_flags"
  if verdict.management_tone_severity == "High":
    return True, "high_tone_severity"
  if verdict.evasiveness_detected and verdict.management_tone_severity in ("Medium", "High"):
    return True, "evasiveness"
  return False, ""


@dataclass
class DecisionSummary:
  run_id: str
  universe_count: int
  clean_count: int
  flagged_count: int
  skipped_count: int
  purged_count: int
  final_pool_count: int
  final_pool: list[str]
  purged: list[dict]
  clean: list[str]
  flagged_passed: list[str]


def run_step5(run_id: str) -> DecisionSummary:
  entries = load_universe(run_id)
  universe_tickers = [e.ticker for e in entries]
  trigger_reports = load_trigger_reports(run_id)
  audits = load_audits(run_id)

  clean = [t for t, r in trigger_reports.items() if r.status == "clean"]
  flagged = [t for t, r in trigger_reports.items() if r.status == "flagged"]
  skipped = [t for t, r in trigger_reports.items() if r.status == "skipped"]
  skipped += [e.ticker for e in entries if e.ticker not in trigger_reports]

  purged: list[dict] = []
  flagged_passed: list[str] = []
  for ticker in flagged:
    audit = audits.get(ticker)
    if not audit:
      skipped.append(ticker)
      continue
    purge, reason = is_purged(audit)
    if purge:
      purged.append({"ticker": ticker, "reason": reason})
    else:
      flagged_passed.append(ticker)

  purged_set = {p["ticker"] for p in purged}
  skipped_set = set(skipped)
  final_pool = [
    t for t in universe_tickers
    if t not in purged_set and t not in skipped_set
  ]

  summary = DecisionSummary(
    run_id=run_id,
    universe_count=len(universe_tickers),
    clean_count=len(clean),
    flagged_count=len(flagged),
    skipped_count=len(skipped_set),
    purged_count=len(purged),
    final_pool_count=len(final_pool),
    final_pool=final_pool,
    purged=purged,
    clean=clean,
    flagged_passed=flagged_passed,
  )

  payload = {
    "run_id": run_id,
    "universe_count": summary.universe_count,
    "clean_count": summary.clean_count,
    "flagged_count": summary.flagged_count,
    "skipped_count": summary.skipped_count,
    "purged_count": summary.purged_count,
    "final_pool_count": summary.final_pool_count,
    "final_pool": summary.final_pool,
    "purged": summary.purged,
    "clean": summary.clean,
    "flagged_passed": summary.flagged_passed,
  }
  write_json(run_dir(run_id) / "final_buy_pool.json", payload)

  lines = [
    f"Run ID: {run_id}",
    f"Universe: {summary.universe_count} | Clean: {summary.clean_count} | "
    f"Flagged: {summary.flagged_count} | Purged: {summary.purged_count} | "
    f"Final pool: {summary.final_pool_count}",
    "",
    "Purged:",
  ]
  for item in summary.purged:
    lines.append(f"- {item['ticker']} ({item['reason']})")
  if not summary.purged:
    lines.append("- none")
  write_text(run_dir(run_id) / "summary.md", "\n".join(lines))
  return summary
