from __future__ import annotations

import os

from forensic_screen.io.cache import read_json, run_dir, subdir, write_json
from forensic_screen.models.triggers import UniverseEntry
from forensic_screen.universe import ProviderContext, get_provider


def _ensure_edgar_identity() -> None:
  identity = os.environ.get("EDGAR_IDENTITY")
  if not identity:
    raise RuntimeError("EDGAR_IDENTITY environment variable is required for CIK mapping")
  from edgar import set_identity

  set_identity(identity)


def map_cik(entry: UniverseEntry) -> UniverseEntry:
  from edgar import Company

  try:
    company = Company(entry.ticker)
    entry.cik = int(company.cik)
    if not entry.name:
      entry.name = getattr(company, "name", None)
  except Exception as exc:
    entry.cik_error = str(exc)
  return entry


def run_step1(
  *,
  run_id: str,
  universe_source: str,
  provider_ctx: ProviderContext,
  source_config: str | None,
  max_tickers: int | None = None,
) -> list[UniverseEntry]:
  provider = get_provider(universe_source, provider_ctx)
  entries = provider.load(max_tickers=max_tickers)

  _ensure_edgar_identity()
  mapped: list[UniverseEntry] = []
  for entry in entries:
    mapped.append(map_cik(entry))

  payload = {
    "source": universe_source,
    "source_config": source_config,
    "count": len(mapped),
    "entries": [e.to_dict() for e in mapped],
  }
  write_json(run_dir(run_id) / "universe.json", payload)
  return mapped


def load_universe(run_id: str) -> list[UniverseEntry]:
  payload = read_json(run_dir(run_id) / "universe.json")
  entries = []
  for row in payload.get("entries", []):
    entries.append(
      UniverseEntry(
        moomoo_code=row["moomoo_code"],
        ticker=row["ticker"],
        name=row.get("name"),
        cik=row.get("cik"),
        cik_error=row.get("cik_error"),
      )
    )
  return entries
