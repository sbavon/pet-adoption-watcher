"""Optional ntfy.sh push notification channel (free instant mobile/desktop alerts).

Enable by adding a GitHub Actions Repository Secret named NTFY_TOPIC.
"""

from __future__ import annotations

import os
import urllib.request
from typing import Any

from ..models import Pet
from .base import Notifier


class NtfyNotifier(Notifier):
    """Sends instant push notifications via ntfy.sh when NTFY_TOPIC is set."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.server = str(config.get("server", "https://ntfy.sh")).rstrip("/")
        self.topic = os.environ.get("NTFY_TOPIC", "").strip()
        self.token = os.environ.get("NTFY_TOKEN", "").strip()

    def is_configured(self) -> bool:
        return bool(self.topic)

    def notify(self, pets: list[Pet]) -> None:
        if not pets or not self.is_configured():
            return

        endpoint = f"{self.server}/{self.topic}"
        has_priority = any(p.is_priority for p in pets)
        if len(pets) == 1:
            pet = pets[0]
            color = pet.color.title() if pet.color else "Unknown"
            prefix = "Photo Added" if pet.alert_reason == "photo_added" else "New Cat Match"
            if pet.is_priority:
                prefix = f"PRIORITY Orange {prefix}"
            title = f"{prefix}: {pet.name} ({pet.source_name})"
            body = f"{pet.name} ({pet.age_text}, {color}) at {pet.source_name}\n{pet.url}"
            click_url = pet.url
            attach_url = pet.photo_url
        else:
            priority_count = sum(1 for p in pets if p.is_priority)
            if priority_count > 0:
                title = f"PRIORITY: {priority_count} Orange + {len(pets) - priority_count} Other Cat Updates!" if priority_count < len(pets) else f"PRIORITY: {len(pets)} Orange Cat Updates!"
            else:
                title = f"{len(pets)} Cat Alert Updates!"
            lines = [
                f"• [{'PRIORITY · ' if p.is_priority else ''}"
                f"{'Photo Added' if p.alert_reason == 'photo_added' else 'New'}] "
                f"{p.name} ({p.age_text}, {(p.color or 'Unknown').title()}) — {p.source_name}\n  {p.url}"
                for p in pets
            ]
            body = "\n".join(lines)
            click_url = pets[0].url
            attach_url = next((p.photo_url for p in pets if p.photo_url), None)

        headers = {
            "Title": title,
            "Priority": "urgent" if has_priority else "default",
            "Tags": "cat",
            "Click": click_url,
            "User-Agent": "pet-adoption-watcher",
        }
        if attach_url:
            headers["Attach"] = attach_url
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        req = urllib.request.Request(
            endpoint,
            data=body.encode("utf-8"),
            method="POST",
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=20):
            print(f"[ntfy] Sent combined push alert for {len(pets)} pet(s)")
