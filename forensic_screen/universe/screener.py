from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

from forensic_screen.models.triggers import UniverseEntry
from forensic_screen.universe.base import entry_from_ticker, normalize_ticker

SKILL_SCRIPTS = os.path.normpath(
  os.path.expanduser("~/.cursor/skills/moomooapi/scripts")
)
SCREEN_SCRIPT = Path(SKILL_SCRIPTS) / "quote" / "get_stock_screen.py"


def _load_build_request():
  if not SCREEN_SCRIPT.exists():
    raise FileNotFoundError(f"moomoo screener script not found: {SCREEN_SCRIPT}")
  spec = importlib.util.spec_from_file_location("get_stock_screen", SCREEN_SCRIPT)
  if spec is None or spec.loader is None:
    raise ImportError("Could not load get_stock_screen module")
  module = importlib.util.module_from_spec(spec)
  sys.path.insert(0, str(SCREEN_SCRIPT.parent.parent))
  spec.loader.exec_module(module)
  return module._build_request


class ScreenerProvider:
  def __init__(self, config_path: str | None):
    if not config_path:
      raise ValueError("--screener-config is required when --universe screener")
    self.config_path = Path(config_path)
    if not self.config_path.exists():
      raise FileNotFoundError(f"Screener config not found: {self.config_path}")

  def load(self, *, max_tickers: int | None = None) -> list[UniverseEntry]:
    if SKILL_SCRIPTS not in sys.path:
      sys.path.insert(0, SKILL_SCRIPTS)
    from common import check_ret, create_quote_context, safe_close  # noqa: E402

    build_request = _load_build_request()
    with self.config_path.open("r", encoding="utf-8") as fh:
      spec = json.load(fh)

    entries: list[UniverseEntry] = []
    seen: set[str] = set()
    page_from = 0
    page_count = 200

    ctx = None
    try:
      ctx = create_quote_context()
      if not hasattr(ctx, "get_stock_screen"):
        raise RuntimeError("OpenD/SDK does not expose get_stock_screen")

      while True:
        req = build_request(spec, page_from, page_count)
        ret, data = ctx.get_stock_screen(req)
        check_ret(ret, data, ctx, "get_stock_screen")
        last_page, _all_count, items = data
        for item in items or []:
          code = item.get("CODE") or item.get("code") or ""
          name = item.get("NAME") or item.get("name")
          if isinstance(code, str) and code.upper().startswith("US."):
            ticker = normalize_ticker(code)
          else:
            ticker = normalize_ticker(str(code))
          if not ticker or ticker in seen:
            continue
          seen.add(ticker)
          entry = entry_from_ticker(ticker, name=name)
          if entry:
            entries.append(entry)
          if max_tickers is not None and len(entries) >= max_tickers:
            return entries

        if last_page or not items:
          break
        page_from += page_count
    finally:
      safe_close(ctx)

    return entries
