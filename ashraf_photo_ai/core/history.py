"""Processing history, stored as JSON in the user's AppData folder."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .config import user_data_dir

MAX_ENTRIES = 500


def history_file() -> Path:
    return user_data_dir() / "history.json"


def load_history() -> list[dict]:
    try:
        return json.loads(history_file().read_text(encoding="utf-8"))
    except Exception:
        return []


def add_entry(kind: str, count: int, done: int, failed: int, seconds: float, preset: str,
              output: str, errors: list[str] | None = None) -> None:
    items = load_history()
    items.insert(0, dict(time=time.strftime("%Y-%m-%d %H:%M"), kind=kind, count=count, done=done,
                         failed=failed, seconds=round(seconds, 1), preset=preset, output=output,
                         errors=(errors or [])[:20]))
    try:
        history_file().write_text(json.dumps(items[:MAX_ENTRIES], ensure_ascii=False, indent=1),
                                  encoding="utf-8")
    except Exception:
        pass


def clear_history() -> None:
    try:
        history_file().unlink()
    except FileNotFoundError:
        pass
