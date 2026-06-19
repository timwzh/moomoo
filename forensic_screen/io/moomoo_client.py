from __future__ import annotations

import os
import sys
import time
from contextlib import contextmanager
from typing import Any, Iterator

SKILL_SCRIPTS = os.path.normpath(
  os.path.expanduser("~/.cursor/skills/moomooapi/scripts")
)
if SKILL_SCRIPTS not in sys.path:
  sys.path.insert(0, SKILL_SCRIPTS)

from common import check_ret, create_quote_context, safe_close  # noqa: E402


class RateLimiter:
  """Token bucket: max `max_calls` per `period_seconds`."""

  def __init__(self, max_calls: int = 28, period_seconds: float = 30.0):
    self.max_calls = max_calls
    self.period_seconds = period_seconds
    self._timestamps: list[float] = []

  def wait(self) -> None:
    now = time.monotonic()
    self._timestamps = [t for t in self._timestamps if now - t < self.period_seconds]
    if len(self._timestamps) >= self.max_calls:
      sleep_for = self.period_seconds - (now - self._timestamps[0]) + 0.05
      if sleep_for > 0:
        time.sleep(sleep_for)
      now = time.monotonic()
      self._timestamps = [t for t in self._timestamps if now - t < self.period_seconds]
    self._timestamps.append(time.monotonic())


FINANCIAL_RATE_LIMITER = RateLimiter(max_calls=28, period_seconds=30.0)


class MoomooQuoteSession:
  """Reuse one OpenD quote connection for many API calls."""

  def __init__(self, *, connect_retries: int = 3, retry_delay: float = 5.0):
    self.connect_retries = connect_retries
    self.retry_delay = retry_delay
    self.ctx = None

  def __enter__(self) -> MoomooQuoteSession:
    last_error: Exception | None = None
    for attempt in range(self.connect_retries):
      try:
        self.ctx = create_quote_context()
        return self
      except Exception as exc:
        last_error = exc
        safe_close(self.ctx)
        self.ctx = None
        if attempt + 1 < self.connect_retries:
          time.sleep(self.retry_delay)
    raise RuntimeError(f"Could not connect to OpenD after {self.connect_retries} attempts") from last_error

  def __exit__(self, exc_type, exc, tb) -> None:
    safe_close(self.ctx)
    self.ctx = None

  def get_financials_statements(
    self,
    code: str,
    *,
    statement_type: int,
    financial_type: int = 10,
    num: int = 12,
    next_key: str | None = None,
  ) -> dict[str, Any]:
    if self.ctx is None:
      raise RuntimeError("MoomooQuoteSession is not connected")
    FINANCIAL_RATE_LIMITER.wait()
    ret, data = self.ctx.get_financials_statements(
      code,
      statement_type=statement_type,
      financial_type=financial_type,
      next_key=next_key,
      num=num,
    )
    check_ret(ret, data, self.ctx, "get financial statements")
    if not isinstance(data, dict):
      return {}
    return data


@contextmanager
def quote_session() -> Iterator[MoomooQuoteSession]:
  with MoomooQuoteSession() as session:
    yield session


def fetch_all_financial_pages(
  code: str,
  *,
  statement_type: int,
  session: MoomooQuoteSession | None = None,
  financial_type: int = 10,
  num: int = 12,
  max_pages: int = 3,
) -> dict[str, Any]:
  merged: dict[str, Any] = {"structure_list": [], "report_list": [], "next_key": "-1"}
  next_key = None

  def _fetch(**kwargs) -> dict[str, Any]:
    if session is not None:
      return session.get_financials_statements(code, **kwargs)
    with MoomooQuoteSession() as one_off:
      return one_off.get_financials_statements(code, **kwargs)

  for _ in range(max_pages):
    page = _fetch(
      statement_type=statement_type,
      financial_type=financial_type,
      num=num,
      next_key=next_key,
    )
    if not page:
      break
    if not merged["structure_list"] and page.get("structure_list"):
      merged["structure_list"] = page["structure_list"]
    merged["report_list"].extend(page.get("report_list") or [])
    next_key = page.get("next_key")
    merged["next_key"] = next_key
    if not next_key or next_key == "-1":
      break
  return merged
