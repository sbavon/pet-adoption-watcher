"""Console notifier for local runs and GitHub Actions logs."""

from __future__ import annotations

from ..models import Pet
from .base import Notifier


class ConsoleNotifier(Notifier):
    """Prints matching pets cleanly to stdout."""

    def notify(self, pets: list[Pet]) -> None:
        for pet in pets:
            print(
                f"  [MATCH] {pet.name} ({pet.source_name}) | "
                f"{pet.sex.title()}, {pet.age_text}, Color: {pet.color or 'unknown'} | "
                f"{pet.url}"
            )
