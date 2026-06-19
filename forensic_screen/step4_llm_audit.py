from __future__ import annotations

import os
from pathlib import Path

from forensic_screen.io.cache import read_json, read_text, subdir, ticker_slug, write_json, write_text
from forensic_screen.llm.prompts import FORENSIC_SYSTEM_PROMPT, build_audit_prompt
from forensic_screen.llm.providers import get_audit_provider, parse_audit_json
from forensic_screen.models.audit import ForensicAuditReport
from forensic_screen.models.triggers import TriggerReport, UniverseEntry
from forensic_screen.step2_quantitative import load_trigger_reports
from forensic_screen.step3_mda_extract import MdaExtract, extract_mda


def audit_ticker(
  ticker: str,
  triggers: TriggerReport,
  mda: MdaExtract,
  *,
  provider_name: str | None = None,
  run_id: str | None = None,
) -> ForensicAuditReport | None:
  name = provider_name or os.getenv("LLM_PROVIDER") or "anthropic"
  provider = get_audit_provider(name, run_id=run_id)
  return provider.audit(ticker, triggers, mda)


def load_mda_extract(run_id: str, entry: UniverseEntry) -> MdaExtract | None:
  slug = ticker_slug(entry.moomoo_code)
  meta_path = subdir(run_id, "mda") / f"{slug}.meta.json"
  text_path = subdir(run_id, "mda") / f"{slug}.txt"
  if not meta_path.exists():
    return None
  meta = read_json(meta_path)
  text = read_text(text_path) if text_path.exists() else ""
  return MdaExtract(
    ticker=meta.get("ticker", entry.ticker),
    moomoo_code=meta.get("moomoo_code", entry.moomoo_code),
    filing_type=meta.get("filing_type", ""),
    period_ended=meta.get("period_ended", ""),
    filing_date=meta.get("filing_date", ""),
    text=text,
    char_count=meta.get("char_count", len(text)),
    error=meta.get("error"),
  )


def run_step4(
  run_id: str,
  tickers: list[str] | None = None,
  *,
  provider_name: str | None = None,
) -> dict[str, ForensicAuditReport]:
  from forensic_screen.llm.providers import default_provider_name
  from forensic_screen.step1_universe import load_universe

  provider = provider_name or default_provider_name()
  reports = load_trigger_reports(run_id)
  flagged = tickers or [t for t, r in reports.items() if r.status == "flagged"]
  by_ticker = {e.ticker: e for e in load_universe(run_id)}

  audits: dict[str, ForensicAuditReport] = {}
  audit_dir = subdir(run_id, "audits")
  exported = 0

  for ticker in flagged:
    trigger_report = reports.get(ticker)
    entry = by_ticker.get(ticker)
    if not trigger_report or not entry:
      continue
    mda = load_mda_extract(run_id, entry)
    if not mda or mda.error or not mda.text:
      mda = extract_mda(entry)
      slug = ticker_slug(entry.moomoo_code)
      write_json(
        subdir(run_id, "mda") / f"{slug}.meta.json",
        {
          "ticker": mda.ticker,
          "moomoo_code": mda.moomoo_code,
          "filing_type": mda.filing_type,
          "period_ended": mda.period_ended,
          "filing_date": mda.filing_date,
          "char_count": mda.char_count,
          "error": mda.error,
        },
      )
      if mda.text:
        write_text(subdir(run_id, "mda") / f"{slug}.txt", mda.text)
    if not mda or mda.error or not mda.text:
      continue

    audit = audit_ticker(
      ticker,
      trigger_report,
      mda,
      provider_name=provider,
      run_id=run_id,
    )
    if audit is None:
      exported += 1
      continue
    audits[ticker] = audit
    write_json(audit_dir / f"{ticker_slug(entry.moomoo_code)}.json", audit.model_dump())

  if provider == "cursor" and exported:
    print(
      f"  Exported {exported} audit prompt(s) to artifacts/{run_id}/audit_prompts/\n"
      f"  Paste each prompt into Cursor, save JSON to artifacts/{run_id}/audit_imports/\n"
      f"  Then: python -m forensic_screen.pipeline import-audits --run-id {run_id}"
    )
  return audits


def import_audits(run_id: str, source_dir: Path | None = None) -> dict[str, ForensicAuditReport]:
  """Load user-supplied audit JSON files into artifacts/{run_id}/audits/."""
  from forensic_screen.step1_universe import load_universe

  src = source_dir or subdir(run_id, "audit_imports")
  if not src.exists():
    raise FileNotFoundError(f"No audit imports directory: {src}")

  by_slug = {ticker_slug(e.moomoo_code): e for e in load_universe(run_id)}
  audit_dir = subdir(run_id, "audits")
  imported: dict[str, ForensicAuditReport] = {}

  for path in sorted(src.glob("*.json")):
    raw = read_text(path)
    audit = parse_audit_json(raw)
    slug = path.stem
    entry = by_slug.get(slug)
    if entry:
      audit = audit.model_copy(
        update={
          "metadata": audit.metadata.model_copy(
            update={"ticker": entry.ticker},
          )
        }
      )
    dest = audit_dir / f"{slug}.json"
    write_json(dest, audit.model_dump())
    imported[audit.metadata.ticker] = audit
  return imported


def load_audits(run_id: str) -> dict[str, ForensicAuditReport]:
  audit_dir = subdir(run_id, "audits")
  audits: dict[str, ForensicAuditReport] = {}
  if not audit_dir.exists():
    return audits
  for path in audit_dir.glob("*.json"):
    data = read_json(path)
    audit = ForensicAuditReport.model_validate(data)
    audits[audit.metadata.ticker] = audit
  return audits
