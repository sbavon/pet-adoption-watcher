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
        if not pets or not self.is_configured():
            return

        # Discord allows up to 10 embeds per webhook message
        for start in range(0, len(pets), 10):
            batch = pets[start : start + 10]
            embeds: list[dict[str, Any]] = []
            for pet in batch:
                prefix = "📸 [Photo Added] " if pet.alert_reason == "photo_added" else "🐱 "
                embed: dict[str, Any] = {
                    "title": f"{prefix}{pet.name} — {pet.source_name}",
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
                embeds.append(embed)

            req = urllib.request.Request(
                self.webhook_url,
                data=json.dumps({"embeds": embeds}).encode("utf-8"),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "pet-adoption-watcher",
                },
            )
            with urllib.request.urlopen(req, timeout=20):
                print(f"[discord] Sent combined webhook alert for {len(batch)} pet(s)")


class SlackWebhookNotifier(Notifier):
    """Sends a single combined alert message to Slack when SLACK_WEBHOOK_URL is set."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.webhook_url = os.environ.get("SLACK_WEBHOOK_URL", "").strip()

    def is_configured(self) -> bool:
        return bool(self.webhook_url)

    def notify(self, pets: list[Pet]) -> None:
        if not pets or not self.is_configured():
            return

        if len(pets) == 1:
            p0 = pets[0]
            label = "Photo Added" if p0.alert_reason == "photo_added" else "New Match"
            header = f":cat: *{label} at {p0.source_name}: {p0.name}*"
        else:
            header = f":cat: *{len(pets)} Cat Alert Updates!*"
        lines = [header]
        for pet in pets:
            color = pet.color.title() if pet.color else "Orange"
            tag = "[Photo Added] " if pet.alert_reason == "photo_added" else ""
            lines.append(
                f"• {tag}*{pet.name}* ({pet.source_name}) — "
                f"{pet.age_text or 'Unknown'}, {pet.sex.title()}, {color} — {pet.url}"
            )

        req = urllib.request.Request(
            self.webhook_url,
            data=json.dumps({"text": "\n".join(lines)}).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": "pet-adoption-watcher",
            },
        )
        with urllib.request.urlopen(req, timeout=20):
            print(f"[slack] Sent combined webhook alert for {len(pets)} pet(s)")
