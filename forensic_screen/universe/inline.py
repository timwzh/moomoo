from __future__ import annotations

from forensic_screen.models.triggers import UniverseEntry
from forensic_screen.universe.base import entry_from_ticker


class InlineTickersProvider:
  def __init__(self, tickers: list[str]):
    self.tickers = tickers

  def load(self, *, max_tickers: int | None = None) -> list[UniverseEntry]:
    if not self.tickers:
      raise ValueError("--tickers or --ticker is required when --universe tickers")

    entries: list[UniverseEntry] = []
    seen: set[str] = set()
    for raw in self.tickers:
      for part in raw.split(","):
        entry = entry_from_ticker(part)
        if entry and entry.ticker not in seen:
          seen.add(entry.ticker)
          entries.append(entry)

    if max_tickers is not None:
      entries = entries[:max_tickers]
    return entries
