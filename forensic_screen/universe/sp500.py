from __future__ import annotations

import csv
import io
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from forensic_screen.models.triggers import UniverseEntry
from forensic_screen.universe.base import entry_from_ticker

DEFAULT_CACHE = Path(__file__).resolve().parent.parent / "config" / "sp500_tickers.json"
WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
GITHUB_CSV = (
  "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/master/data/constituents.csv"
)
USER_AGENT = "forensic-screen/0.1 (moomoo research; EDGAR fair access)"


def _fetch_url(url: str) -> bytes:
  req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
  with urllib.request.urlopen(req, timeout=60) as resp:
    return resp.read()


class SP500Provider:
  def __init__(self, cache_path: str | None = None, *, refresh: bool = False):
    self.cache_path = Path(cache_path) if cache_path else DEFAULT_CACHE
    self.refresh = refresh

  def load(self, *, max_tickers: int | None = None) -> list[UniverseEntry]:
    payload = self._load_cache() if not self.refresh else None
    if payload is None:
      payload = self._fetch_and_cache()

    entries: list[UniverseEntry] = []
    for row in payload.get("tickers", []):
      sym = row.get("symbol") or row.get("ticker")
      name = row.get("name")
      entry = entry_from_ticker(sym, name=name)
      if entry:
        entries.append(entry)

    if max_tickers is not None:
      entries = entries[:max_tickers]
    return entries

  def _load_cache(self) -> dict | None:
    if not self.cache_path.exists():
      return None
    with self.cache_path.open("r", encoding="utf-8") as fh:
      return json.load(fh)

  def _fetch_from_wikipedia(self) -> list[dict]:
    html = _fetch_url(WIKI_URL)
    tables = pd.read_html(io.BytesIO(html))
    df = tables[0]
    tickers = []
    for _, row in df.iterrows():
      sym = str(row["Symbol"]).replace(".", "-")
      tickers.append({"symbol": sym, "name": str(row.get("Security", ""))})
    return tickers

  def _fetch_from_github(self) -> list[dict]:
    raw = _fetch_url(GITHUB_CSV).decode("utf-8")
    reader = csv.DictReader(io.StringIO(raw))
    tickers = []
    for row in reader:
      sym = str(row["Symbol"]).replace(".", "-")
      tickers.append({"symbol": sym, "name": str(row.get("Name", ""))})
    return tickers

  def _fetch_and_cache(self) -> dict:
    source = WIKI_URL
    try:
      tickers = self._fetch_from_wikipedia()
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError, IndexError):
      tickers = self._fetch_from_github()
      source = GITHUB_CSV

    payload = {
      "fetched_at": datetime.now(timezone.utc).isoformat(),
      "source": source,
      "tickers": tickers,
    }
    self.cache_path.parent.mkdir(parents=True, exist_ok=True)
    with self.cache_path.open("w", encoding="utf-8") as fh:
      json.dump(payload, fh, indent=2, ensure_ascii=False)
    return payload
