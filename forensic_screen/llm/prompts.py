from __future__ import annotations

from forensic_screen.models.triggers import TriggerReport

FORENSIC_SYSTEM_PROMPT = (
  "You are an elite forensic accountant and quantitative equity analyst. "
  "Analyze MD&A text cynically for hidden risks. Return only structured JSON matching the schema."
)


def build_audit_prompt(ticker: str, triggers: TriggerReport, mda_text: str, filing_meta: dict) -> str:
  trigger_block = triggers.to_prompt_block()
  filing_type = filing_meta.get("filing_type") or "10-K"
  return f"""You are operating as an elite forensic accountant and quantitative equity analyst.
Our data pipeline has calculated the financial metrics for {ticker} and triggered the following numeric anomalies:

[HARD-CODED TRIGGERS]:
{trigger_block}

Your task is to thoroughly analyze the provided MD&A (Item 7) text to extract the qualitative underlying truths behind these metrics. Audit the text across all six dimensions of our investment matrix.

Filing type: {filing_type}
Period ended: {filing_meta.get("period_ended", "unknown")}

--- MD&A TEXT BEGIN ---
{mda_text}
--- MD&A TEXT END ---

Examine the text and construct a comprehensive response matching the required JSON schema exactly. Do not include conversational prose outside the structured fields."""
