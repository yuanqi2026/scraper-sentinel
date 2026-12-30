from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .extract import Snapshot


class StoreError(RuntimeError):
    pass


class SnapshotStore:
    def __init__(self, root: str, monitor: str):
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", monitor).strip("-") or "monitor"
        self.root = Path(root).resolve()
        self.monitor = monitor
        self.directory = self.root / safe
        self.baseline_path = self.directory / "baseline.json"
        self.latest_path = self.directory / "latest.json"
        self.history_dir = self.directory / "history"

    def ensure(self) -> None:
        self.history_dir.mkdir(parents=True, exist_ok=True)

    def has_baseline(self) -> bool:
        return self.baseline_path.exists()

    def save_baseline(self, snapshot: Snapshot) -> None:
        self.ensure()
        _atomic_json(self.baseline_path, snapshot.to_dict())

    def load_baseline(self) -> Snapshot:
        if not self.baseline_path.exists():
            raise StoreError(
                f"No baseline for '{self.monitor}'. Run `sentinel capture --config ...` first."
            )
        return Snapshot.from_dict(_read_json(self.baseline_path))

    def save_latest(self, snapshot: Snapshot) -> str:
        self.ensure()
        _atomic_json(self.latest_path, snapshot.to_dict())
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        history_path = self.history_dir / f"{stamp}.json"
        _atomic_json(history_path, snapshot.to_dict())
        return str(history_path)

    def load_latest(self) -> Snapshot:
        if not self.latest_path.exists():
            raise StoreError("No captured snapshot yet")
        return Snapshot.from_dict(_read_json(self.latest_path))

    def promote_latest_to_baseline(self) -> Snapshot:
        latest = self.load_latest()
        self.save_baseline(latest)
        return latest

    def save_report(self, name: str, data: Dict[str, Any]) -> str:
        self.ensure()
        path = self.directory / name
        _atomic_json(path, data)
        return str(path)


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _atomic_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
