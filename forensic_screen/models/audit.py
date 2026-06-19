from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AuditMetadata(BaseModel):
  model_config = ConfigDict(extra="forbid")

  ticker: str
  filing_type: str
  period_ended: str


class ProfitabilityAudit(BaseModel):
  model_config = ConfigDict(extra="forbid")

  margin_compression_drivers: str
  pricing_power_status: Literal["Stable", "Weakening", "Enhanced"]
  cost_or_expense_anomalies: str


class OperationalEfficiencyAudit(BaseModel):
  model_config = ConfigDict(extra="forbid")

  inventory_slowdown_root_cause: str
  collection_or_receivables_risk: Literal["Low", "Medium", "High"]
  demand_degradation_signals: str


class InvestmentReturnAudit(BaseModel):
  model_config = ConfigDict(extra="forbid")

  roic_decay_justification: str
  capital_expenditure_efficiency: Literal["Productive", "Destructive", "Defensive"]
  competitor_headwinds_mentioned: str


class CashFlowHealthAudit(BaseModel):
  model_config = ConfigDict(extra="forbid")

  ocf_net_income_divergence_reason: str
  liquidity_constraints_identified: str
  free_cash_flow_sustainability: str


class RiskEarningsQualityAudit(BaseModel):
  model_config = ConfigDict(extra="forbid")

  one_time_gains_dependency: Literal["Low", "Medium", "High"]
  accounting_cosmetics_or_wash_signals: str
  bad_debt_or_write_down_exposure: str


class DebtCapitalStructureAudit(BaseModel):
  model_config = ConfigDict(extra="forbid")

  off_balance_sheet_arrangements: str
  hidden_contractual_commitments: str
  financial_elasticity_score: Literal["Low", "Medium", "High"]


class FinalSentimentAndVerdict(BaseModel):
  model_config = ConfigDict(extra="forbid")

  management_tone_severity: Literal["Low", "Medium", "High"]
  evasiveness_detected: bool
  black_swan_red_flags: str
  audit_verdict_summary: str


class ForensicAuditReport(BaseModel):
  model_config = ConfigDict(extra="forbid")

  metadata: AuditMetadata
  profitability_audit: ProfitabilityAudit
  operational_efficiency_audit: OperationalEfficiencyAudit
  investment_return_audit: InvestmentReturnAudit
  cash_flow_health_audit: CashFlowHealthAudit
  risk_earnings_quality_audit: RiskEarningsQualityAudit
  debt_capital_structure_audit: DebtCapitalStructureAudit
  final_sentiment_and_verdict: FinalSentimentAndVerdict


class PipelineRunState(BaseModel):
  run_id: str
  universe_source: str
  source_config: str | None = None
  artifacts_root: str

  @classmethod
  def default_artifacts_root(cls) -> Path:
    from forensic_screen.io.cache import DEFAULT_ARTIFACTS_ROOT

    return DEFAULT_ARTIFACTS_ROOT
