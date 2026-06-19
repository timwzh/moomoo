from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ARTIFACTS_ROOT = PACKAGE_ROOT.parent / "artifacts"


def new_run_id() -> str:
  now = datetime.now(timezone.utc)
  return now.strftime("%Y%m%d-%H%M%S")


def run_dir(run_id: str, root: Path | None = None) -> Path:
  base = root or DEFAULT_ARTIFACTS_ROOT
  path = base / run_id
  path.mkdir(parents=True, exist_ok=True)
  return path


def subdir(run_id: str, name: str, root: Path | None = None) -> Path:
  path = run_dir(run_id, root) / name
  path.mkdir(parents=True, exist_ok=True)
  return path


def write_json(path: Path, payload: Any) -> None:
  path.parent.mkdir(parents=True, exist_ok=True)
  with path.open("w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2, ensure_ascii=False, default=str)


def read_json(path: Path) -> Any:
  with path.open("r", encoding="utf-8") as fh:
    return json.load(fh)


def write_text(path: Path, text: str) -> None:
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(text, encoding="utf-8")


def read_text(path: Path) -> str:
  return path.read_text(encoding="utf-8")


def ticker_slug(moomoo_code: str) -> str:
  return moomoo_code.replace(".", "_")
