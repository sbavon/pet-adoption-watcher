"""Normalized domain models shared across all shelter providers and notifiers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Pet:
    """Normalized representation of an adoptable pet from any shelter site."""

    source_id: str
    source_name: str
    pet_id: str
    name: str
    species: str  # lowercase, e.g. "cat", "dog"
    sex: str  # lowercase, e.g. "female", "male", "unknown"
    age_text: str
    age_months: Optional[float]
    breed: str
    color: str
    url: str
    secondary_url: Optional[str] = None
    photo_url: Optional[str] = None
    brought_date: Optional[str] = None
    description: Optional[str] = None
    shelter_info: Optional[str] = None
    city: Optional[str] = None
    alert_reason: str = "new"  # "new" or "photo_added"
    is_priority: bool = False

    @property
    def uid(self) -> str:
        """Globally unique identifier across all shelters."""
        return f"{self.source_id}:{self.pet_id}"


@dataclass
class SearchCriteria:
    """User-defined matching rules applied uniformly across all shelters."""

    species: list[str] = field(default_factory=lambda: ["cat"])
    sex: list[str] = field(default_factory=lambda: ["female"])
    max_age_months: Optional[float] = 12.0
    color_keywords: list[str] = field(default_factory=list)
    exclude_color_keywords: list[str] = field(default_factory=list)
    priority_color_keywords: list[str] = field(default_factory=list)
    require_photo_for_non_priority: bool = False


@dataclass
class ShelterConfig:
    """Configuration for a single shelter source."""

    id: str
    name: str
    provider: str
    enabled: bool = True
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class AppConfig:
    """Top-level watcher configuration."""

    criteria: SearchCriteria
    shelters: list[ShelterConfig]
    notifiers: dict[str, dict[str, Any]]
