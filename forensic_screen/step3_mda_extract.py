from __future__ import annotations

from dataclasses import dataclass

from forensic_screen.io.cache import subdir, ticker_slug, write_json, write_text
from forensic_screen.models.triggers import UniverseEntry
from forensic_screen.step1_universe import load_universe


@dataclass
class MdaExtract:
  ticker: str
  moomoo_code: str
  filing_type: str
  period_ended: str
  filing_date: str
  text: str
  char_count: int
  error: str | None = None


def _extract_mda_from_filing(filing) -> str:
  try:
    obj = filing.obj()
  except Exception:
    obj = None

  if obj is not None:
    for accessor in (
      lambda o: getattr(o, "management_discussion", None),
      lambda o: o["Item 7"] if hasattr(o, "__getitem__") else None,
      lambda o: o.view("Item 7") if hasattr(o, "view") else None,
    ):
      try:
        text = accessor(obj)
        if text:
          return str(text).strip()
      except Exception:
        continue

  try:
    full_text = filing.text()
    marker = "ITEM 7"
    upper = full_text.upper()
    start = upper.find(marker)
    if start >= 0:
      end = upper.find("ITEM 7A", start + 10)
      if end < 0:
        end = upper.find("ITEM 8", start + 10)
      chunk = full_text[start:end if end > start else None]
      if len(chunk.strip()) > 500:
        return chunk.strip()
  except Exception:
    pass
  return ""


def extract_mda(entry: UniverseEntry) -> MdaExtract:
  import os

  from edgar import Company, set_identity

  identity = os.environ.get("EDGAR_IDENTITY")
  if identity:
    set_identity(identity)

  result = MdaExtract(
    ticker=entry.ticker,
    moomoo_code=entry.moomoo_code,
    filing_type="",
    period_ended="",
    filing_date="",
    text="",
    char_count=0,
  )
  if not entry.cik:
    result.error = entry.cik_error or "Missing CIK"
    return result

  try:
    company = Company(entry.cik)
    filing = company.latest("10-Q")
    if filing is None:
      filing = company.latest("10-K")
    if filing is None:
      result.error = "No 10-Q or 10-K found"
      return result

    result.filing_type = filing.form
    result.filing_date = str(getattr(filing, "filing_date", ""))
    result.period_ended = str(getattr(filing, "period_of_report", "") or getattr(filing, "report_date", ""))
    text = _extract_mda_from_filing(filing)
    if len(text) < 500:
      result.error = f"MD&A too short ({len(text)} chars)"
      return result
    result.text = text
    result.char_count = len(text)
    return result
  except Exception as exc:
    result.error = str(exc)
    return result


def run_step3(run_id: str, tickers: list[str] | None = None) -> dict[str, MdaExtract]:
  entries = load_universe(run_id)
  by_ticker = {e.ticker: e for e in entries}
  targets = tickers or list(by_ticker.keys())

  results: dict[str, MdaExtract] = {}
  mda_dir = subdir(run_id, "mda")
  for ticker in targets:
    entry = by_ticker.get(ticker)
    if not entry:
      continue
    extract = extract_mda(entry)
    results[ticker] = extract
    slug = ticker_slug(entry.moomoo_code)
    meta = {
      "ticker": extract.ticker,
      "moomoo_code": extract.moomoo_code,
      "filing_type": extract.filing_type,
      "period_ended": extract.period_ended,
      "filing_date": extract.filing_date,
      "char_count": extract.char_count,
      "error": extract.error,
    }
    write_json(mda_dir / f"{slug}.meta.json", meta)
    if extract.text:
      write_text(mda_dir / f"{slug}.txt", extract.text)
  return results
