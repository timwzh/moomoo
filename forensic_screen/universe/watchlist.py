from __future__ import annotations

import csv
from pathlib import Path

from forensic_screen.models.triggers import UniverseEntry
from forensic_screen.universe.base import entry_from_ticker


class WatchlistProvider:
  def __init__(self, path: str | None):
    if not path:
      raise ValueError("--watchlist is required when --universe watchlist")
    self.path = Path(path)

  def load(self, *, max_tickers: int | None = None) -> list[UniverseEntry]:
    if not self.path.exists():
      raise FileNotFoundError(f"Watchlist not found: {self.path}")

    entries: list[UniverseEntry] = []
    seen: set[str] = set()

    if self.path.suffix.lower() == ".csv":
      with self.path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
          ticker = row.get("ticker") or row.get("symbol") or row.get("code") or ""
          name = row.get("name")
          entry = entry_from_ticker(ticker, name=name)
          if entry and entry.ticker not in seen:
            seen.add(entry.ticker)
            entries.append(entry)
    else:
      for line in self.path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
          continue
          # bare ticker or US.AAPL
        if "," in line and not line.upper().startswith("US."):
          parts = [p.strip() for p in line.split(",", 1)]
          entry = entry_from_ticker(parts[0], name=parts[1] if len(parts) > 1 else None)
        else:
          entry = entry_from_ticker(line)
        if entry and entry.ticker not in seen:
          seen.add(entry.ticker)
          entries.append(entry)

    if max_tickers is not None:
      entries = entries[:max_tickers]
    return entries
