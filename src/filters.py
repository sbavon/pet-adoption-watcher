"""Unified pet criteria filtering used across all shelter providers."""

from __future__ import annotations

import re

from .models import Pet, SearchCriteria


def matches_basic_criteria(pet: Pet, criteria: SearchCriteria) -> bool:
    """Check species, sex, and age without requiring coat color (useful for pre-filtering)."""
    if criteria.species and pet.species.lower() not in criteria.species:
        return False

    if criteria.sex and pet.sex.lower() not in criteria.sex:
        return False

    if criteria.max_age_months is not None:
        if pet.age_months is None:
            return False
        if pet.age_months >= criteria.max_age_months:
            return False

    return True


def _contains_keyword(text: str, keyword: str) -> bool:
    """Match whole word/phrase keyword case-insensitively."""
    pattern = r"\b" + re.escape(keyword.lower()) + r"\b"
    return re.search(pattern, text.lower()) is not None


def matches_color_criteria(color_text: str, criteria: SearchCriteria) -> bool:
    """Check coat color against include and exclude keyword lists."""
    normalized = (color_text or "").strip().lower()

    if criteria.color_keywords:
        if not any(_contains_keyword(normalized, kw) for kw in criteria.color_keywords):
            return False

    if criteria.exclude_color_keywords:
        if any(_contains_keyword(normalized, kw) for kw in criteria.exclude_color_keywords):
            return False

    return True


def matches_criteria(pet: Pet, criteria: SearchCriteria) -> bool:
    """Return True if a Pet matches all configured search criteria."""
    return matches_basic_criteria(pet, criteria) and matches_color_criteria(
        pet.color, criteria
    )


def is_priority_pet(pet: Pet, criteria: SearchCriteria) -> bool:
    """Return True if a Pet matches configured priority coat color keywords."""
    if not criteria.priority_color_keywords:
        return False

    normalized = (pet.color or "").strip().lower()
    if not normalized:
        return False

    if not any(_contains_keyword(normalized, kw) for kw in criteria.priority_color_keywords):
        return False

    if criteria.exclude_color_keywords:
        if any(_contains_keyword(normalized, kw) for kw in criteria.exclude_color_keywords):
            return False

    return True
