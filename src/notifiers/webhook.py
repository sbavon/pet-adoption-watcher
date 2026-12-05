"""Optional Discord and Slack webhook notifiers."""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

from ..models import Pet
from .base import Notifier


class DiscordWebhookNotifier(Notifier):
    """Sends rich embeds to Discord when DISCORD_WEBHOOK_URL is set."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()

    def is_configured(self) -> bool:
        return bool(self.webhook_url)

    def notify(self, pets: list[Pet]) -> None:
        if not self.is_configured():
            return

        for pet in pets:
            embed: dict[str, Any] = {
                "title": f"🐱 {pet.name} — {pet.source_name}",
                "url": pet.url,
                "color": 0xF97316,
                "fields": [
                    {"name": "Age", "value": pet.age_text or "Unknown", "inline": True},
                    {"name": "Sex", "value": pet.sex.title(), "inline": True},
                    {
                        "name": "Color",
                        "value": pet.color.title() if pet.color else "Unknown",
                        "inline": True,
                    },
                    {"name": "Breed", "value": pet.breed or "Unknown", "inline": True},
                ],
            }
            if pet.photo_url:
                embed["image"] = {"url": pet.photo_url}
            if pet.shelter_info:
                embed["footer"] = {"text": pet.shelter_info}

            req = urllib.request.Request(
                self.webhook_url,
                data=json.dumps({"embeds": [embed]}).encode("utf-8"),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "pet-adoption-watcher",
                },
            )
            with urllib.request.urlopen(req, timeout=20):
                print(f"[discord] Sent webhook alert for {pet.uid}")


class SlackWebhookNotifier(Notifier):
    """Sends alerts to Slack when SLACK_WEBHOOK_URL is set."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.webhook_url = os.environ.get("SLACK_WEBHOOK_URL", "").strip()

    def is_configured(self) -> bool:
        return bool(self.webhook_url)

    def notify(self, pets: list[Pet]) -> None:
        if not self.is_configured():
            return

        for pet in pets:
            color = pet.color.title() if pet.color else "Orange"
            text = (
                f":cat: *New Match at {pet.source_name}: {pet.name}*\n"
                f"• Age: {pet.age_text or 'Unknown'} | Sex: {pet.sex.title()} | Color: {color}\n"
                f"• Link: {pet.url}"
            )
            req = urllib.request.Request(
                self.webhook_url,
                data=json.dumps({"text": text}).encode("utf-8"),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "pet-adoption-watcher",
                },
            )
            with urllib.request.urlopen(req, timeout=20):
                print(f"[slack] Sent webhook alert for {pet.uid}")
