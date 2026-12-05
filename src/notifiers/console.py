"""Console notifier for local runs and GitHub Actions logs."""

from __future__ import annotations

from ..models import Pet
from .base import Notifier


class ConsoleNotifier(Notifier):
    """Prints matching pets cleanly to stdout."""

    def notify(self, pets: list[Pet]) -> None:
        for pet in pets:
            base = "PHOTO ADDED" if pet.alert_reason == "photo_added" else "MATCH"
            tag = f"PRIORITY {base}" if pet.is_priority else base
            print(
                f"  [{tag}] {pet.name} ({pet.source_name}) | "
                f"{pet.sex.title()}, {pet.age_text}, Color: {pet.color or 'unknown'} | "
                f"{pet.url}"
            )
