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
    return "📸 Photo Added" if pet.alert_reason == "photo_added" else "🆕 New"


def format_issue_title(pets: list[Pet]) -> str:
    """Build a concise issue title for one or multiple newly matched / photo-updated pets."""
    if len(pets) == 1:
        pet = pets[0]
        color = pet.color.title() if pet.color else "Orange"
        age = pet.age_text or "Under 1 year"
        if pet.alert_reason == "photo_added":
            return f"📸 [{pet.source_name}] {pet.name} — Photo Added! ({age}, {color})"
        return f"🐱 [{pet.source_name}] {pet.name} — {age}, {color}"

    all_photo = all(p.alert_reason == "photo_added" for p in pets)
    any_photo = any(p.alert_reason == "photo_added" for p in pets)

    if any_photo and not all_photo:
        label_parts = [
            f"{p.name} ({'Photo Added' if p.alert_reason == 'photo_added' else 'New'})"
            for p in pets[:4]
        ]
        names = ", ".join(label_parts)
    else:
        names = ", ".join(p.name for p in pets[:4])

    if len(pets) > 4:
        names += f" +{len(pets) - 4} more"

    shelters = list(dict.fromkeys(p.source_name for p in pets))
    scope = f"({shelters[0]})" if len(shelters) == 1 else f"across {len(shelters)} shelters"

    if all_photo:
        return f"📸 {len(pets)} Photos Added {scope}: {names}"
    if any_photo:
        return f"🐱 {len(pets)} Cat Updates {scope}: {names}"
    return f"🐱 {len(pets)} New Matches {scope}: {names}"


def _format_pet_section(pet: Pet) -> list[str]:
    """Render detailed markdown block for a single pet."""
    badge = f" ({_status_badge(pet)})" if pet.alert_reason == "photo_added" else ""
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
    """Render a single issue body covering one or multiple pets."""
    lines: list[str] = []

    if len(pets) > 1:
        lines.extend(
            [
                f"Found **{len(pets)}** matching pet update(s):",
                "",
                "| Update | Name | Shelter | Age | Coat Color | Link |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for pet in pets:
            color = pet.color.title() if pet.color else "Unknown"
            age = pet.age_text or "Unknown"
            lines.append(
                f"| {_status_badge(pet)} | **{pet.name}** | {pet.source_name} | {age} | {color} | [View]({pet.url}) |"
            )
        lines.extend(["", "---", ""])

    for idx, pet in enumerate(pets):
        if idx > 0:
            lines.extend(["", "---", ""])
        lines.extend(_format_pet_section(pet))

    uids = ", ".join(pet.uid for pet in pets)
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
        extra_labels = ["photo-added"] if any(p.alert_reason == "photo_added" for p in pets) else []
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

