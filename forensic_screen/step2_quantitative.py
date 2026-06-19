from __future__ import annotations

from dataclasses import dataclass

from forensic_screen.io.cache import read_json, subdir, ticker_slug, write_json, write_text
from forensic_screen.metrics.calculator import run_quantitative_screen
from forensic_screen.models.triggers import TriggerReport, UniverseEntry
from forensic_screen.step1_universe import load_universe


def run_step2(
  run_id: str,
  entries: list[UniverseEntry] | None = None,
  *,
  triggers_config_path: str,
) -> dict[str, TriggerReport]:
  if entries is None:
    entries = load_universe(run_id)
  eligible = [e for e in entries if e.cik and not e.cik_error]
  return run_quantitative_screen(eligible, run_id, triggers_config_path=triggers_config_path)


def load_trigger_reports(run_id: str) -> dict[str, TriggerReport]:
  trigger_dir = subdir(run_id, "triggers")
  reports: dict[str, TriggerReport] = {}
  if not trigger_dir.exists():
    return reports
  for path in trigger_dir.glob("*.json"):
    data = read_json(path)
    report = TriggerReport.model_validate(data)
    reports[report.ticker] = report
  return reports


def flagged_tickers(reports: dict[str, TriggerReport]) -> list[str]:
  return [t for t, r in reports.items() if r.status == "flagged"]
