"""Persistence for previously alerted pets to avoid duplicate notifications."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Pet


class SeenPetsStore:
    """JSON-backed store of already-alerted pet UIDs."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.seen: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self.seen = {}
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.seen = dict(data.get("seen", {}))

    def is_seen(self, uid: str) -> bool:
        return uid in self.seen

    def mark_seen(self, pet: Pet) -> None:
        self.seen[pet.uid] = {
            "source_id": pet.source_id,
            "pet_id": pet.pet_id,
            "name": pet.name,
            "age_text": pet.age_text,
            "color": pet.color,
            "url": pet.url,
            "first_seen_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"seen": dict(sorted(self.seen.items()))}
        self.path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
