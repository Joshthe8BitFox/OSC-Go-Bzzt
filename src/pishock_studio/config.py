from __future__ import annotations

import json
import os
from pathlib import Path

from .models import Mapping, Settings


def config_path() -> Path:
    base = Path(os.getenv("APPDATA", Path.home() / ".config")) / "OSC-Go-Bzzt"
    return base / "config.json"


def load(path: Path | None = None) -> Settings:
    target = path or config_path()
    if path is None and not target.exists():
        legacy = target.parent.parent / "PiShockStudio" / "config.json"
        if legacy.exists():
            target = legacy
    if not target.exists():
        return Settings()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        # All older direct/capture modes migrate to driver-free OSCQuery.
        data["capture_mode"] = "oscquery"
        mappings = [Mapping.from_dict(item) for item in data.pop("mappings", [])]
        valid = {key for key in Settings.__dataclass_fields__ if key != "mappings"}
        return Settings(**{key: val for key, val in data.items() if key in valid}, mappings=mappings)
    except (OSError, ValueError, TypeError):
        return Settings()


def save(settings: Settings, path: Path | None = None) -> None:
    target = path or config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = {key: getattr(settings, key) for key in Settings.__dataclass_fields__ if key != "mappings"}
    data["mappings"] = [mapping.to_dict() for mapping in settings.mappings]
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(target)
