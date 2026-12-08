"""Configuration loader for config.json."""

from __future__ import annotations

import json
from pathlib import Path

from .models import AppConfig, SearchCriteria, ShelterConfig


def load_config(path: str | Path) -> AppConfig:
    """Load and normalize watcher configuration from a JSON file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))

    raw_criteria = raw.get("criteria", {})
    criteria = SearchCriteria(
        species=[s.strip().lower() for s in raw_criteria.get("species", ["cat"])],
        sex=[s.strip().lower() for s in raw_criteria.get("sex", [])],
        max_age_months=(
            float(raw_criteria["max_age_months"])
            if raw_criteria.get("max_age_months") is not None
            else None
        ),
        color_keywords=[
            k.strip().lower() for k in raw_criteria.get("color_keywords", []) if k.strip()
        ],
        exclude_color_keywords=[
            k.strip().lower()
            for k in raw_criteria.get("exclude_color_keywords", [])
            if k.strip()
        ],
        priority_color_keywords=[
            k.strip().lower()
            for k in raw_criteria.get("priority_color_keywords", [])
            if k.strip()
        ],
        require_photo_for_non_priority=bool(
            raw_criteria.get("require_photo_for_non_priority", False)
        ),
    )

    shelters = [
        ShelterConfig(
            id=item["id"],
            name=item["name"],
            provider=item["provider"].strip().lower(),
            enabled=bool(item.get("enabled", True)),
            config=dict(item.get("config", {})),
        )
        for item in raw.get("shelters", [])
    ]

    notifiers = dict(raw.get("notifiers", {}))
    return AppConfig(criteria=criteria, shelters=shelters, notifiers=notifiers)
