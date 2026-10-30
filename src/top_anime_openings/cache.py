from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from platformdirs import user_cache_path

CACHE_VERSION = 1


class ApiCache:
    """Filesystem cache for GraphQL responses."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (user_cache_path("tao", appauthor=False) / "api" / "animethemes")

    def key(self, operation: str, variables: dict[str, Any]) -> str:
        payload = json.dumps(
            {
                "cache_version": CACHE_VERSION,
                "operation": operation,
                "variables": variables,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def path(self, operation: str, variables: dict[str, Any]) -> Path:
        return self.root / f"{self.key(operation, variables)}.json"

    def get(self, operation: str, variables: dict[str, Any]) -> dict[str, Any] | None:
        path = self.path(operation, variables)
        if not path.exists():
            return None

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

        if isinstance(data, dict):
            return data
        return None

    def set(self, operation: str, variables: dict[str, Any], payload: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.path(operation, variables)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(payload, sort_keys=True, indent=2), encoding="utf-8")
        os.replace(tmp, path)
