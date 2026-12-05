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
        if not self.is_configured():
            return

        endpoint = f"{self.server}/{self.topic}"
        for pet in pets:
            color = pet.color.title() if pet.color else "Orange"
            body = (
                f"{pet.name} ({pet.age_text}, {color}) at {pet.source_name}\n"
                f"{pet.url}"
            )
            headers = {
                "Title": f"New Cat Match: {pet.name} ({pet.source_name})",
                "Priority": "high",
                "Tags": "cat",
                "Click": pet.url,
                "User-Agent": "pet-adoption-watcher",
            }
            if pet.photo_url:
                headers["Attach"] = pet.photo_url
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"

            req = urllib.request.Request(
                endpoint,
                data=body.encode("utf-8"),
                method="POST",
                headers=headers,
            )
            with urllib.request.urlopen(req, timeout=20):
                print(f"[ntfy] Sent push alert for {pet.uid}")
