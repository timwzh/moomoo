from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from forensic_screen.io.cache import DEFAULT_ARTIFACTS_ROOT, new_run_id, run_dir
from forensic_screen.step1_universe import run_step1
from forensic_screen.step2_quantitative import run_step2
from forensic_screen.step3_mda_extract import run_step3
from forensic_screen.llm.providers import default_provider_name
from forensic_screen.step4_llm_audit import audit_ticker, import_audits
from forensic_screen.step5_decision import run_step5
from forensic_screen.universe import ProviderContext

PACKAGE_ROOT = Path(__file__).resolve().parent
DEFAULT_SCREENER = PACKAGE_ROOT / "config" / "screener_us_default.json"
DEFAULT_TRIGGERS = PACKAGE_ROOT / "config" / "triggers.yaml"
DEFAULT_SP500_CACHE = PACKAGE_ROOT / "config" / "sp500_tickers.json"


def _load_env() -> None:
  load_dotenv()
  load_dotenv(PACKAGE_ROOT.parent / ".env")


def _validate_universe_args(args: argparse.Namespace) -> None:
  if args.universe == "screener" and not args.screener_config:
    raise SystemExit("--screener-config is required when --universe screener")
  if args.universe == "watchlist" and not args.watchlist:
    raise SystemExit("--watchlist is required when --universe watchlist")
  if args.universe == "tickers" and not args.tickers and not args.ticker:
    raise SystemExit("--tickers or --ticker is required when --universe tickers")


def _provider_context(args: argparse.Namespace) -> ProviderContext:
  tickers: list[str] = []
  if args.tickers:
    tickers.extend(args.tickers.split(","))
  if args.ticker:
    tickers.extend(args.ticker)
  return ProviderContext(
    screener_config=args.screener_config,
    watchlist_path=args.watchlist,
    tickers=tickers,
    sp500_refresh=args.sp500_refresh,
    sp500_cache_path=str(DEFAULT_SP500_CACHE),
  )


def _source_config_label(args: argparse.Namespace) -> str | None:
  if args.universe == "screener":
    return args.screener_config
  if args.universe == "watchlist":
    return args.watchlist
  if args.universe == "tickers":
    return ",".join(_provider_context(args).tickers or [])
  if args.universe == "sp500":
    return str(DEFAULT_SP500_CACHE)
  return None


def cmd_run(args: argparse.Namespace) -> int:
  _load_env()
  _validate_universe_args(args)
  if args.llm_provider is None:
    args.llm_provider = default_provider_name()
  run_id = args.run_id or new_run_id()
  run_dir(run_id, Path(args.artifacts_root) if args.artifacts_root else None)

  start_step = args.from_step or 1
  triggers_path = args.triggers or str(DEFAULT_TRIGGERS)
  ctx = _provider_context(args)
  source_config = _source_config_label(args)

  entries = None
  if start_step <= 1:
    print(f"[Step 1] Building universe ({args.universe})...")
    entries = run_step1(
      run_id=run_id,
      universe_source=args.universe,
      provider_ctx=ctx,
      source_config=source_config,
      max_tickers=args.max_tickers,
    )
    print(f"  Loaded {len(entries)} tickers")

  if start_step <= 2:
    print("[Step 2] Quantitative screening...")
    reports = run_step2(run_id, entries, triggers_config_path=triggers_path)
    flagged_n = sum(1 for r in reports.values() if r.status == "flagged")
    clean_n = sum(1 for r in reports.values() if r.status == "clean")
    print(f"  Clean: {clean_n} | Flagged: {flagged_n} | Skipped: {len(reports) - clean_n - flagged_n}")

  if args.dry_run:
    print(f"Run complete (dry-run). Artifacts: {run_dir(run_id)}")
    return 0

  if start_step <= 3 and not args.skip_llm:
    print("[Step 3] Extracting MD&A for flagged tickers...")
    from forensic_screen.step2_quantitative import flagged_tickers, load_trigger_reports

    tickers = flagged_tickers(load_trigger_reports(run_id))
    mda = run_step3(run_id, tickers)
    ok = sum(1 for m in mda.values() if not m.error)
    print(f"  Extracted MD&A for {ok}/{len(mda)} flagged tickers")

  if start_step <= 4 and not args.skip_llm:
    print(f"[Step 4] LLM forensic audit (provider: {args.llm_provider})...")
    from forensic_screen.step4_llm_audit import run_step4

    audits = run_step4(run_id, provider_name=args.llm_provider)
    if audits:
      print(f"  Completed {len(audits)} audits")
    elif args.llm_provider == "cursor":
      print("  Prompts exported — complete audits in Cursor, then import-audits")

  if start_step <= 5 and not args.skip_llm:
    from forensic_screen.step4_llm_audit import load_audits

    if args.llm_provider == "cursor" and not load_audits(run_id):
      print("[Step 5] Skipped — no imported audits yet. Run import-audits first.")
      print(f"Artifacts: {run_dir(run_id)}")
      return 0

    print("[Step 5] Final decision...")
    summary = run_step5(run_id)
    print(
      f"Run ID: {summary.run_id} | Universe: {summary.universe_count} | "
      f"Clean: {summary.clean_count} | Flagged: {summary.flagged_count} | "
      f"Purged: {summary.purged_count} | Final pool: {summary.final_pool_count}"
    )
    print(f"Artifacts: {run_dir(run_id)}")
  return 0


def cmd_audit_one(args: argparse.Namespace) -> int:
  _load_env()
  if args.llm_provider is None:
    args.llm_provider = default_provider_name()
  from forensic_screen.models.triggers import TriggerReport
  from forensic_screen.step3_mda_extract import extract_mda
  from forensic_screen.universe.base import entry_from_ticker

  if not args.triggers_file:
    raise SystemExit("--triggers-file is required for audit-one")
  from forensic_screen.io.cache import read_json, write_json

  trigger_report = TriggerReport.model_validate(read_json(Path(args.triggers_file)))
  entry = entry_from_ticker(args.code.replace("US.", ""))
  if not entry:
    raise SystemExit(f"Invalid code: {args.code}")
  from forensic_screen.step1_universe import map_cik

  entry = map_cik(entry)
  mda = extract_mda(entry)
  if mda.error:
    raise SystemExit(f"MD&A extraction failed: {mda.error}")
  audit = audit_ticker(
    entry.ticker,
    trigger_report,
    mda,
    provider_name=args.llm_provider,
  )
  if audit is None:
    raise SystemExit(
      "Cursor provider exports prompts only. Use --llm-provider ollama|openai|anthropic for auto audit."
    )
  out = Path(args.output) if args.output else Path(f"audit_{entry.ticker}.json")
  write_json(out, audit.model_dump())
  print(f"Wrote {out}")
  return 0


def cmd_import_audits(args: argparse.Namespace) -> int:
  _load_env()
  if not args.run_id:
    raise SystemExit("--run-id is required")
  imported = import_audits(args.run_id)
  print(f"Imported {len(imported)} audit(s) for run {args.run_id}")
  if args.continue_step5:
    summary = run_step5(args.run_id)
    print(
      f"Run ID: {summary.run_id} | Final pool: {summary.final_pool_count} | "
      f"Purged: {summary.purged_count}"
    )
  return 0


def build_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(description="Forensic equity screening pipeline")
  sub = parser.add_subparsers(dest="command", required=True)

  run = sub.add_parser("run", help="Run pipeline")
  run.add_argument("--universe", choices=["screener", "watchlist", "sp500", "tickers"], default="screener")
  run.add_argument("--screener-config", default=str(DEFAULT_SCREENER))
  run.add_argument("--watchlist")
  run.add_argument("--tickers", help="Comma-separated tickers")
  run.add_argument("--ticker", action="append", help="Repeatable ticker flag")
  run.add_argument("--sp500-refresh", action="store_true")
  run.add_argument("--triggers", default=str(DEFAULT_TRIGGERS))
  run.add_argument("--run-id")
  run.add_argument("--from-step", type=int, choices=[1, 2, 3, 4, 5])
  run.add_argument("--max-tickers", type=int)
  run.add_argument("--dry-run", action="store_true", help="Run Steps 1-2 only")
  run.add_argument("--skip-llm", action="store_true", help="Stop after Step 2/3 prep")
  run.add_argument(
    "--llm-provider",
    choices=["cursor", "ollama", "openai", "anthropic"],
    default=None,
    help="Step 4 backend (default: cursor if no API keys, else anthropic/openai)",
  )
  run.add_argument("--artifacts-root", default=str(DEFAULT_ARTIFACTS_ROOT))
  run.set_defaults(func=cmd_run)

  imp = sub.add_parser("import-audits", help="Import Cursor/manual audit JSON files")
  imp.add_argument("--run-id", required=True)
  imp.add_argument("--continue-step5", action="store_true", help="Run Step 5 after import")
  imp.set_defaults(func=cmd_import_audits)

  audit = sub.add_parser("audit-one", help="Audit a single ticker")
  audit.add_argument("code", help="Ticker or US.AAPL code")
  audit.add_argument("--triggers-file", required=True)
  audit.add_argument("--output")
  audit.add_argument(
    "--llm-provider",
    choices=["cursor", "ollama", "openai", "anthropic"],
    default=None,
  )
  audit.set_defaults(func=cmd_audit_one)
  return parser


def main(argv: list[str] | None = None) -> None:
  parser = build_parser()
  args = parser.parse_args(argv)
  code = args.func(args)
  sys.exit(code or 0)


if __name__ == "__main__":
  main()
