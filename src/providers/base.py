"""Base interface for pluggable shelter providers."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Pet, SearchCriteria, ShelterConfig


class ShelterProvider(ABC):
    """Abstract base class for a shelter data source.

    To add a new shelter platform (e.g. Shelterluv, Adopt-a-Pet, or a custom website):
      1. Subclass ShelterProvider in src/providers/<platform>.py
      2. Implement fetch_pets(self, criteria) returning normalized Pet objects
      3. Register the provider name in src/providers/__init__.py
      4. Add an entry in config.json under "shelters"
    """

    def __init__(self, shelter: ShelterConfig) -> None:
        self.shelter = shelter

    @abstractmethod
    def fetch_pets(self, criteria: SearchCriteria) -> list[Pet]:
        """Fetch adoptable pets from this shelter.

        Providers may use `criteria` to skip unnecessary detail-page fetches for
        obvious non-matches (such as wrong species, sex, or age), while final
        filtering is still enforced centrally by `src.filters.matches_criteria`.
        """

    def validate_candidates(self, pets: list[Pet]) -> list[Pet]:
        """Optionally validate or enrich candidate pets right before alerting.

        Called only on pets that are about to trigger an alert (after criteria
        filtering, cross-source deduplication, and seen-state filtering) so
        providers can skip expensive per-pet detail fetches on already-seen pets.
        """
        return pets
