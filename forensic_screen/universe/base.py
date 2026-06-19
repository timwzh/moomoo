from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from forensic_screen.models.triggers import UniverseEntry


def normalize_ticker(raw: str) -> str:
  value = raw.strip().upper()
  if not value or value.startswith("#"):
    return ""
  if value.startswith("US."):
    value = value[3:]
  return re.sub(r"[^A-Z0-9.-]", "", value)


def to_moomoo_code(ticker: str) -> str:
  return f"US.{normalize_ticker(ticker)}"


def entry_from_ticker(ticker: str, name: str | None = None) -> UniverseEntry | None:
  sym = normalize_ticker(ticker)
  if not sym:
    return None
  return UniverseEntry(moomoo_code=to_moomoo_code(sym), ticker=sym, name=name)


class UniverseProvider(Protocol):
  def load(self, *, max_tickers: int | None = None) -> list[UniverseEntry]: ...


@dataclass
class ProviderContext:
  screener_config: str | None = None
  watchlist_path: str | None = None
  tickers: list[str] | None = None
  sp500_refresh: bool = False
  sp500_cache_path: str | None = None
