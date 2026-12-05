"""Provider registry for multi-shelter support."""

from __future__ import annotations

from ..models import ShelterConfig
from .base import ShelterProvider
from .petconnect24 import PetConnect24Provider
from .petsmart_charities import PetSmartCharitiesProvider

PROVIDER_REGISTRY: dict[str, type[ShelterProvider]] = {
    "24petconnect": PetConnect24Provider,
    "petsmart_charities": PetSmartCharitiesProvider,
}


def build_provider(shelter: ShelterConfig) -> ShelterProvider:
    """Instantiate the configured ShelterProvider for a shelter entry."""
    provider_cls = PROVIDER_REGISTRY.get(shelter.provider)
    if provider_cls is None:
        available = ", ".join(sorted(PROVIDER_REGISTRY))
        raise ValueError(
            f"Unknown shelter provider '{shelter.provider}' for '{shelter.id}'. "
            f"Available providers: {available}"
        )
    return provider_cls(shelter)
