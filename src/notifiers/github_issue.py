"""GitHub Issue notifier — opens one combined issue per run for all newly matched pets.

Because GitHub emails repository owners/watchers when a new issue is created,
combining all new matches into a single issue keeps notifications clean (1 email
per run instead of one per cat).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from ..models import Pet
from .base import Notifier


def _status_badge(pet: Pet) -> str:
    base = "📸 Photo Added" if pet.alert_reason == "photo_added" else "🆕 New"
    if pet.is_priority:
        return f"🧡 Priority · {base}"
    return base


def format_issue_title(pets: list[Pet]) -> str:
    """Build a concise issue title for one or multiple newly matched / photo-updated pets."""
    priority_pets = [p for p in pets if p.is_priority]
    other_pets = [p for p in pets if not p.is_priority]
    ordered = [*priority_pets, *other_pets]

    if len(ordered) == 1:
        pet = ordered[0]
        color = pet.color.title() if pet.color else "Unknown"
        age = pet.age_text or "Under 1 year"
        if pet.is_priority:
            if pet.alert_reason == "photo_added":
                return f"🧡 PRIORITY 📸 [{pet.source_name}] {pet.name} — Photo Added! ({age}, {color})"
            return f"🧡 PRIORITY [{pet.source_name}] {pet.name} — {age}, {color}"
        if pet.alert_reason == "photo_added":
            return f"📸 [{pet.source_name}] {pet.name} — Photo Added! ({age}, {color})"
        return f"🐱 [{pet.source_name}] {pet.name} — {age}, {color}"

    priority_count = len(priority_pets)
    other_count = len(other_pets)
    is_mixed = priority_count > 0 and other_count > 0

    all_photo = all(p.alert_reason == "photo_added" for p in ordered)
    any_photo = any(p.alert_reason == "photo_added" for p in ordered)

    name_parts: list[str] = []
    for p in ordered[:4]:
        star = "🧡 " if (is_mixed and p.is_priority) else ""
        if any_photo and not all_photo:
            reason = "Photo Added" if p.alert_reason == "photo_added" else "New"
            name_parts.append(f"{star}{p.name} ({reason})")
        else:
            name_parts.append(f"{star}{p.name}")
    names = ", ".join(name_parts)

    if len(ordered) > 4:
        names += f" +{len(ordered) - 4} more"

    shelters = list(dict.fromkeys(p.source_name for p in ordered))
    scope = f"({shelters[0]})" if len(shelters) == 1 else f"across {len(shelters)} shelters"

    if is_mixed:
        if all_photo:
            return f"🧡 PRIORITY: {priority_count} Orange + {other_count} Other Photos Added {scope}: {names}"
        if any_photo:
            return f"🧡 PRIORITY: {priority_count} Orange + {other_count} Other Cat Updates {scope}: {names}"
        return f"🧡 PRIORITY: {priority_count} Orange + {other_count} Other New Matches {scope}: {names}"

    if priority_count > 0:
        if all_photo:
            return f"🧡 PRIORITY 📸 {len(ordered)} Photos Added {scope}: {names}"
        if any_photo:
            return f"🧡 PRIORITY {len(ordered)} Cat Updates {scope}: {names}"
        return f"🧡 PRIORITY {len(ordered)} New Matches {scope}: {names}"

    if all_photo:
        return f"📸 {len(ordered)} Photos Added {scope}: {names}"
    if any_photo:
        return f"🐱 {len(ordered)} Cat Updates {scope}: {names}"
    return f"🐱 {len(ordered)} New Matches {scope}: {names}"


def _format_pet_section(pet: Pet) -> list[str]:
    """Render detailed markdown block for a single pet."""
    show_badge = pet.is_priority or pet.alert_reason == "photo_added"
    badge = f" ({_status_badge(pet)})" if show_badge else ""
    lines: list[str] = [f"### {pet.name} (`{pet.pet_id}`) — {pet.source_name}{badge}", ""]
    if pet.photo_url:
        lines.append(f"![{pet.name}]({pet.photo_url})")
        lines.append("")

    lines.extend(
        [
            "| Field | Details |",
            "| --- | --- |",
            f"| **Update** | {_status_badge(pet)} |",
            f"| **Shelter** | {pet.source_name} |",
            f"| **Species** | {pet.species.title()} |",
            f"| **Sex** | {pet.sex.title()} |",
            f"| **Age** | {pet.age_text or 'Unknown'} |",
            f"| **Coat Color** | {pet.color.title() if pet.color else 'Unknown'} |",
            f"| **Breed** | {pet.breed or 'Unknown'} |",
        ]
    )
    if pet.brought_date:
        lines.append(f"| **At Shelter Since** | {pet.brought_date} |")

    lines.append("")
    lines.append(f"👉 **View on {pet.source_name}:** {pet.url}")
    if pet.secondary_url:
        lines.append(f"🔗 **Upstream 24Petconnect Listing:** {pet.secondary_url}")

    if pet.description:
        lines.extend(["", f"> {pet.description}"])

    if pet.shelter_info:
        lines.extend(["", f"**Adoption Info:** {pet.shelter_info}"])

    return lines


def format_issue_body(pets: list[Pet]) -> str:
    """Render a single issue body covering one or multiple pets (priority first)."""
    priority_pets = [p for p in pets if p.is_priority]
    other_pets = [p for p in pets if not p.is_priority]
    ordered = [*priority_pets, *other_pets]

    lines: list[str] = []

    if len(ordered) > 1:
        if priority_pets and other_pets:
            header = (
                f"Found **{len(ordered)}** matching pet update(s) "
                f"(**{len(priority_pets)} 🧡 priority orange**, {len(other_pets)} other):"
            )
        elif priority_pets:
            header = f"Found **{len(ordered)}** 🧡 priority orange pet update(s):"
        else:
            header = f"Found **{len(ordered)}** matching pet update(s):"

        lines.extend(
            [
                header,
                "",
                "| Update | Name | Shelter | Age | Coat Color | Link |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for pet in ordered:
            color = pet.color.title() if pet.color else "Unknown"
            age = pet.age_text or "Unknown"
            lines.append(
                f"| {_status_badge(pet)} | **{pet.name}** | {pet.source_name} | {age} | {color} | [View]({pet.url}) |"
            )
        lines.extend(["", "---", ""])

    if priority_pets and other_pets:
        lines.extend(["## 🧡 Priority Matches (Orange)", ""])
        for idx, pet in enumerate(priority_pets):
            if idx > 0:
                lines.extend(["", "---", ""])
            lines.extend(_format_pet_section(pet))
        lines.extend(["", "---", "", "## 🐱 Other Matches", ""])
        for idx, pet in enumerate(other_pets):
            if idx > 0:
                lines.extend(["", "---", ""])
            lines.extend(_format_pet_section(pet))
    else:
        for idx, pet in enumerate(ordered):
            if idx > 0:
                lines.extend(["", "---", ""])
            lines.extend(_format_pet_section(pet))

    uids = ", ".join(pet.uid for pet in ordered)
    lines.extend(["", f"<!-- pet-uids: {uids} -->"])
    return "\n".join(lines)


class GitHubIssueNotifier(Notifier):
    """Creates a single combined GitHub Issue per run using GITHUB_TOKEN."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.token = os.environ.get("GITHUB_TOKEN", "").strip()
        self.repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
        self.base_labels = list(config.get("labels", ["new-match"]))

    def is_configured(self) -> bool:
        return bool(self.token and self.repo)

    def notify(self, pets: list[Pet]) -> None:
        if not pets or not self.is_configured():
            return

        api_url = f"https://api.github.com/repos/{self.repo}/issues"
        shelter_labels = [pet.source_id.replace("_", "-") for pet in pets]
        extra_labels: list[str] = []
        if any(p.is_priority for p in pets):
            extra_labels.append("priority-orange")
        if any(p.alert_reason == "photo_added" for p in pets):
            extra_labels.append("photo-added")
        labels = list(dict.fromkeys([*self.base_labels, *extra_labels, *shelter_labels]))
        payload = {
            "title": format_issue_title(pets),
            "body": format_issue_body(pets),
            "labels": labels,
        }
        req = urllib.request.Request(
            api_url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "pet-adoption-watcher",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                created = json.loads(resp.read().decode("utf-8"))
                print(
                    f"[github-issue] Opened #{created.get('number')} "
                    f"for {len(pets)} pet(s): {created.get('html_url')}"
                )
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8", errors="ignore")
            raise RuntimeError(
                f"GitHub API error {err.code} creating combined issue: {body}"
            ) from err

