from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class TriggerDimension(str, Enum):
  PROFITABILITY = "profitability"
  EFFICIENCY = "efficiency"
  ROIC = "roic"
  CASH_FLOW = "cash_flow"
  EARNINGS_QUALITY = "earnings_quality"
  DEBT = "debt"


class DimensionTrigger(BaseModel):
  dimension: TriggerDimension
  metric: str
  description: str
  values: dict = Field(default_factory=dict)
  periods: list[str] = Field(default_factory=list)
  threshold: str = ""


class TriggerReport(BaseModel):
  ticker: str
  moomoo_code: str
  status: Literal["clean", "flagged", "skipped"] = "clean"
  skip_reason: str | None = None
  triggers: list[DimensionTrigger] = Field(default_factory=list)

  @property
  def has_triggers(self) -> bool:
    return len(self.triggers) > 0

  def to_prompt_block(self) -> str:
    if not self.triggers:
      return "None detected."
    lines = []
    for t in self.triggers:
      lines.append(f"- {t.dimension.value.title()} / {t.metric}: {t.description}")
    return "\n".join(lines)


@dataclass
class UniverseEntry:
  moomoo_code: str
  ticker: str
  name: str | None = None
  cik: int | None = None
  cik_error: str | None = None

  def to_dict(self) -> dict:
    return {
      "moomoo_code": self.moomoo_code,
      "ticker": self.ticker,
      "name": self.name,
      "cik": self.cik,
      "cik_error": self.cik_error,
    }
