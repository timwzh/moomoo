from __future__ import annotations

import json
import os
import re
from typing import Protocol

from forensic_screen.models.audit import ForensicAuditReport
from forensic_screen.models.triggers import TriggerReport
from forensic_screen.step3_mda_extract import MdaExtract
from forensic_screen.llm.prompts import FORENSIC_SYSTEM_PROMPT, build_audit_prompt


class AuditProvider(Protocol):
  name: str

  def audit(
    self,
    ticker: str,
    triggers: TriggerReport,
    mda: MdaExtract,
  ) -> ForensicAuditReport | None: ...


def _finalize_audit(
  audit: ForensicAuditReport,
  ticker: str,
  mda: MdaExtract,
) -> ForensicAuditReport:
  audit.metadata.ticker = ticker
  audit.metadata.filing_type = mda.filing_type or audit.metadata.filing_type
  audit.metadata.period_ended = mda.period_ended or audit.metadata.period_ended
  return audit


def parse_audit_json(raw: str) -> ForensicAuditReport:
  text = raw.strip()
  if text.startswith("```"):
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
  data = json.loads(text)
  return ForensicAuditReport.model_validate(data)


def _build_user_prompt(ticker: str, triggers: TriggerReport, mda: MdaExtract) -> str:
  return build_audit_prompt(
    ticker,
    triggers,
    mda.text,
    {"filing_type": mda.filing_type, "period_ended": mda.period_ended},
  )


def _schema_instructions() -> str:
  schema = ForensicAuditReport.model_json_schema()
  return (
    "Return ONLY valid JSON matching this schema (no markdown fences, no prose):\n"
    f"{json.dumps(schema, indent=2)}"
  )


class AnthropicProvider:
  name = "anthropic"

  def audit(self, ticker: str, triggers: TriggerReport, mda: MdaExtract) -> ForensicAuditReport:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
      raise RuntimeError("ANTHROPIC_API_KEY is required for --llm-provider anthropic")

    from anthropic import Anthropic

    client = Anthropic(api_key=api_key)
    model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    prompt = _build_user_prompt(ticker, triggers, mda)
    response = client.messages.parse(
      model=model,
      max_tokens=8192,
      system=FORENSIC_SYSTEM_PROMPT,
      messages=[{"role": "user", "content": prompt}],
      output_format=ForensicAuditReport,
    )
    audit = response.parsed_output
    if audit is None:
      raise RuntimeError(f"Anthropic returned no parsed output for {ticker}")
    return _finalize_audit(audit, ticker, mda)


class OpenAIProvider:
  name = "openai"

  def audit(self, ticker: str, triggers: TriggerReport, mda: MdaExtract) -> ForensicAuditReport:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
      raise RuntimeError("OPENAI_API_KEY is required for --llm-provider openai")

    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    model = os.getenv("OPENAI_MODEL", "gpt-4o")
    prompt = _build_user_prompt(ticker, triggers, mda) + "\n\n" + _schema_instructions()
    response = client.chat.completions.parse(
      model=model,
      messages=[
        {"role": "system", "content": FORENSIC_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
      ],
      response_format=ForensicAuditReport,
    )
    audit = response.choices[0].message.parsed
    if audit is None:
      raise RuntimeError(f"OpenAI returned no parsed output for {ticker}")
    return _finalize_audit(audit, ticker, mda)


class OllamaProvider:
  name = "ollama"

  def audit(self, ticker: str, triggers: TriggerReport, mda: MdaExtract) -> ForensicAuditReport:
    import urllib.error
    import urllib.request

    base = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "llama3.2")
    prompt = _build_user_prompt(ticker, triggers, mda) + "\n\n" + _schema_instructions()
    payload = json.dumps(
      {
        "model": model,
        "messages": [
          {"role": "system", "content": FORENSIC_SYSTEM_PROMPT},
          {"role": "user", "content": prompt},
        ],
        "stream": False,
        "format": "json",
      }
    ).encode("utf-8")
    req = urllib.request.Request(
      f"{base}/api/chat",
      data=payload,
      headers={"Content-Type": "application/json"},
      method="POST",
    )
    try:
      with urllib.request.urlopen(req, timeout=600) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
      raise RuntimeError(
        f"Ollama request failed ({exc}). Install Ollama and run: ollama pull {model}"
      ) from exc

    content = body.get("message", {}).get("content", "")
    audit = parse_audit_json(content)
    return _finalize_audit(audit, ticker, mda)


class CursorProvider:
  """Export audit prompts for manual review in Cursor chat (no API key)."""

  name = "cursor"

  def __init__(self, run_id: str):
    self.run_id = run_id

  def audit(self, ticker: str, triggers: TriggerReport, mda: MdaExtract) -> ForensicAuditReport | None:
    from forensic_screen.io.cache import subdir, ticker_slug, write_text

    prompt = _build_user_prompt(ticker, triggers, mda)
    schema_block = _schema_instructions()
    slug = ticker_slug(mda.moomoo_code)
    out_dir = subdir(self.run_id, "audit_prompts")
    path = out_dir / f"{slug}.md"
    readme = subdir(self.run_id, "audit_imports")
    readme.mkdir(parents=True, exist_ok=True)

    content = f"""# Forensic audit prompt — {ticker}

Copy everything below into a **new Cursor chat** (or any LLM). Ask it to return **only JSON**
matching the schema at the bottom. Save the JSON response to:

`artifacts/{self.run_id}/audit_imports/{slug}.json`

Then run:

```bash
python -m forensic_screen.pipeline import-audits --run-id {self.run_id}
python -m forensic_screen.pipeline run --from-step 5 --run-id {self.run_id}
```

---

{prompt}

---

## Required JSON schema

{schema_block}
"""
    write_text(path, content)
    return None


def get_audit_provider(name: str, *, run_id: str | None = None):
  providers = {
    "anthropic": AnthropicProvider,
    "openai": OpenAIProvider,
    "ollama": OllamaProvider,
  }
  if name == "cursor":
    if not run_id:
      raise ValueError("run_id is required for cursor provider")
    return CursorProvider(run_id)
  cls = providers.get(name)
  if cls is None:
    raise ValueError(f"Unknown LLM provider: {name}. Choose: cursor, ollama, openai, anthropic")
  return cls()


def default_provider_name() -> str:
  explicit = os.getenv("LLM_PROVIDER")
  if explicit:
    return explicit
  if os.getenv("ANTHROPIC_API_KEY"):
    return "anthropic"
  if os.getenv("OPENAI_API_KEY"):
    return "openai"
  return "cursor"
