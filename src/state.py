"""Persistence for previously alerted pets to avoid duplicate notifications."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Pet


class SeenPetsStore:
    """JSON-backed store of already-alerted, stale-skipped, and pending-verification pet UIDs."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.seen: dict[str, dict[str, Any]] = {}
        self.pending: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self.seen = {}
            self.pending = {}
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.seen = dict(data.get("seen", {}))
        self.pending = dict(data.get("pending", {}))

    def is_seen(self, uid: str) -> bool:
        return uid in self.seen

    def is_stale(self, uid: str) -> bool:
        entry = self.seen.get(uid)
        return bool(entry and entry.get("status") == "stale_adopted")

    def has_photo(self, uid: str) -> bool:
        entry = self.seen.get(uid)
        if not entry:
            return False
        # Default True for legacy entries without the field so old records don't spam
        return bool(entry.get("has_photo", True))

    def needs_photo_alert(self, pet: Pet) -> bool:
        """Return True if a previously alerted active pet had no photo and now has one."""
        if self.is_stale(pet.uid):
            return False
        return self.is_seen(pet.uid) and not self.has_photo(pet.uid) and bool(pet.photo_url)

    def unverified_attempts(self, uid: str) -> int:
        entry = self.pending.get(uid)
        if not entry:
            return 0
        return int(entry.get("attempts", 0))

    def record_unverified(self, pet: Pet) -> int:
        """Record a deferred unverified check and return the updated attempt count."""
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        existing = self.pending.get(pet.uid, {})
        attempts = int(existing.get("attempts", 0)) + 1
        entry: dict[str, Any] = {
            "source_id": pet.source_id,
            "pet_id": pet.pet_id,
            "name": pet.name,
            "attempts": attempts,
            "first_deferred_utc": existing.get("first_deferred_utc", now),
            "last_deferred_utc": now,
        }
        if pet.city:
            entry["city"] = pet.city
        self.pending[pet.uid] = entry
        return attempts

    def prune_pending(self, checked_source_ids: set[str], current_uids: set[str]) -> bool:
        """Drop pending entries from checked shelters that disappeared from search results."""
        to_remove = [
            uid
            for uid, entry in self.pending.items()
            if str(entry.get("source_id", "")) in checked_source_ids and uid not in current_uids
        ]
        for uid in to_remove:
            del self.pending[uid]
        return bool(to_remove)

    def mark_stale(self, pet: Pet) -> None:
        """Permanently record a confirmed stale/already-adopted listing so it never alerts."""
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        existing = self.seen.get(pet.uid, {})
        entry: dict[str, Any] = {
            "source_id": pet.source_id,
            "pet_id": pet.pet_id,
            "name": pet.name,
            "age_text": pet.age_text,
            "color": pet.color,
            "url": pet.url,
            "has_photo": True,
            "photo_url": pet.photo_url,
            "status": "stale_adopted",
            "first_seen_utc": existing.get("first_seen_utc", now),
        }
        if pet.city:
            entry["city"] = pet.city
        elif "city" in existing:
            entry["city"] = existing["city"]
        self.seen[pet.uid] = entry
        self.pending.pop(pet.uid, None)

    def mark_seen(self, pet: Pet) -> None:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        existing = self.seen.get(pet.uid, {})
        was_missing_photo = bool(existing) and not bool(existing.get("has_photo", True))

        entry: dict[str, Any] = {
            "source_id": pet.source_id,
            "pet_id": pet.pet_id,
            "name": pet.name,
            "age_text": pet.age_text,
            "color": pet.color,
            "url": pet.url,
            "has_photo": bool(pet.photo_url),
            "photo_url": pet.photo_url,
            "first_seen_utc": existing.get("first_seen_utc", now),
        }
        if pet.city:
            entry["city"] = pet.city
        elif "city" in existing:
            entry["city"] = existing["city"]
        if was_missing_photo and pet.photo_url:
            entry["photo_added_utc"] = now
        elif "photo_added_utc" in existing:
            entry["photo_added_utc"] = existing["photo_added_utc"]

        self.seen[pet.uid] = entry
        self.pending.pop(pet.uid, None)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {"seen": dict(sorted(self.seen.items()))}
        if self.pending:
            payload["pending"] = dict(sorted(self.pending.items()))
        self.path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
