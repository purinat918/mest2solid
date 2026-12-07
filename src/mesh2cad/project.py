"""Non-destructive Project Workspace & Transaction Log Manager.

Implements the standardized Mesh2CAD delivery folder layout (01_Original_Mesh
through 10_Reports) and maintains a reproducible JSON event log + snapshots
so original inputs are never overwritten and failed steps can roll back cleanly.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_SUBDIRS: tuple[str, ...] = (
    "01_Original_Mesh",
    "02_Cleaned_Mesh",
    "03_Analysis",
    "04_Reference_Curves",
    "05_Surface",
    "06_Solid",
    "07_Inspection",
    "08_Mold",
    "09_Export",
    "10_Reports",
)


class ProjectWorkspace:
    """Manages a single reverse-engineering project directory on disk."""

    def __init__(self, root: str | Path, name: str | None = None) -> None:
        self.root = Path(root).resolve()
        self.name = name or self.root.name
        self.manifest_path = self.root / "project_manifest.json"
        self.history_path = self.root / "10_Reports" / "transaction_log.jsonl"

    def initialize(self) -> Path:
        """Create the canonical 10-folder structure if missing."""
        self.root.mkdir(parents=True, exist_ok=True)
        for sub in PROJECT_SUBDIRS:
            (self.root / sub).mkdir(parents=True, exist_ok=True)
        if not self.manifest_path.exists():
            self.write_manifest(
                {
                    "project_name": self.name,
                    "created_at_utc": datetime.now(timezone.utc).isoformat(),
                    "status": "initialized",
                    "artifacts": {},
                }
            )
        return self.root

    def subdir(self, name: str) -> Path:
        """Return a validated project subdirectory."""
        if name not in PROJECT_SUBDIRS:
            raise ValueError(f"Unknown project folder: {name}")
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def read_manifest(self) -> dict[str, Any]:
        """Load project_manifest.json."""
        if not self.manifest_path.exists():
            return {}
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def write_manifest(self, data: dict[str, Any]) -> None:
        """Persist project_manifest.json atomically via temp file."""
        tmp = self.manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.manifest_path)

    def update_artifact(self, key: str, value: Any) -> None:
        """Record an artifact path or summary in project_manifest.json."""
        manifest = self.read_manifest()
        artifacts = manifest.setdefault("artifacts", {})
        artifacts[key] = value
        manifest["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
        self.write_manifest(manifest)

    def log_event(self, step: str, status: str, details: dict[str, Any] | None = None) -> None:
        """Append an immutable step event to transaction_log.jsonl."""
        self.subdir("10_Reports")
        entry = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "step": step,
            "status": status,
            "details": details or {},
        }
        with self.history_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def backup_file(self, path: str | Path) -> Path | None:
        """Create a timestamped backup in 10_Reports/backups before overwriting."""
        src = Path(path)
        if not src.exists():
            return None
        backup_dir = self.subdir("10_Reports") / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dst = backup_dir / f"{src.stem}.{stamp}{src.suffix}"
        shutil.copy2(src, dst)
        return dst

    def save_checkpoint(self, stage: str, state: dict[str, Any]) -> Path:
        """Save a per-stage checkpoint JSON so users can rewind/re-edit any step."""
        cp_dir = self.subdir("10_Reports") / "checkpoints"
        cp_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "stage": stage,
            "saved_at_utc": datetime.now(timezone.utc).isoformat(),
            "state": state,
        }
        cp_path = cp_dir / f"{stage}.json"
        cp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return cp_path

    def load_checkpoint(self, stage: str) -> dict[str, Any] | None:
        """Load a previously saved stage checkpoint if present."""
        cp_path = self.subdir("10_Reports") / "checkpoints" / f"{stage}.json"
        if not cp_path.exists():
            return None
        return json.loads(cp_path.read_text(encoding="utf-8"))

    def list_checkpoints(self) -> list[str]:
        """Return available checkpoint stage names."""
        cp_dir = self.subdir("10_Reports") / "checkpoints"
        if not cp_dir.exists():
            return []
        return sorted(p.stem for p in cp_dir.glob("*.json"))
