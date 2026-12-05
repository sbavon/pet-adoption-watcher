"""Base interface for alert notifiers."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Pet


class Notifier(ABC):
    """Abstract alert delivery channel."""

    @abstractmethod
    def notify(self, pets: list[Pet]) -> None:
        """Send alerts for newly discovered matching pets."""
