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


MAX_ISSUE_BODY_CHARS = 62000


def _format_pet_section(pet: Pet, include_shelter_info: bool = True) -> list[str]:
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

    if include_shelter_info and pet.shelter_info:
        lines.extend(["", f"**Adoption Info:** {pet.shelter_info}"])

    return lines


def _format_compact_pet_section(pet: Pet) -> list[str]:
    """Render a compact markdown block (used for very large batches near GitHub's 65k limit)."""
    color = pet.color.title() if pet.color else "Unknown"
    age = pet.age_text or "Unknown"
    breed = pet.breed or "Unknown"
    lines: list[str] = [f"### {pet.name} (`{pet.pet_id}`) — {pet.source_name}"]
    if pet.photo_url:
        lines.extend(["", f"![{pet.name}]({pet.photo_url})"])
    lines.extend(
        [
            "",
            f"{_status_badge(pet)} · {pet.sex.title()} · {age} · **Coat Color:** {color} · {breed} · [View Listing]({pet.url})",
        ]
    )
    return lines


def _format_shelter_info_footer(pets: list[Pet]) -> list[str]:
    """Render deduplicated shelter adoption notes once at the bottom of multi-pet digests."""
    seen_infos: dict[str, str] = {}
    for pet in pets:
        if pet.shelter_info and pet.shelter_info not in seen_infos:
            label = pet.source_id.replace("_", " ").title()
            seen_infos[pet.shelter_info] = label
    if not seen_infos:
        return []
    lines = ["", "---", "", "## 🏠 Shelter Adoption Info", ""]
    for info, label in seen_infos.items():
        lines.append(f"- **{label}:** {info}")
    return lines


def _build_body(
    priority_pets: list[Pet],
    other_pets: list[Pet],
    compact_other: bool = False,
    omit_other_cards: bool = False,
) -> str:
    ordered = [*priority_pets, *other_pets]
    is_multi = len(ordered) > 1
    lines: list[str] = []

    if is_multi:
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

    include_inline_shelter_info = not is_multi

    def _render_group(group: list[Pet], compact: bool) -> None:
        for idx, pet in enumerate(group):
            if idx > 0:
                lines.extend(["", "---", ""])
            if compact:
                lines.extend(_format_compact_pet_section(pet))
            else:
                lines.extend(_format_pet_section(pet, include_shelter_info=include_inline_shelter_info))

    if priority_pets and other_pets:
        lines.extend(["## 🧡 Priority Matches (Orange)", ""])
        _render_group(priority_pets, compact=False)
        if not omit_other_cards:
            lines.extend(["", "---", "", "## 🐱 Other Matches", ""])
            _render_group(other_pets, compact=compact_other)
        else:
            lines.extend(
                [
                    "",
                    "---",
                    "",
                    f"_All **{len(other_pets)}** other matching cats are linked in the summary table above._",
                ]
            )
    elif not omit_other_cards:
        _render_group(ordered, compact=(compact_other and not priority_pets))
    else:
        lines.append(
            f"_All **{len(ordered)}** matching cats are linked in the summary table above._"
        )

    if is_multi:
        lines.extend(_format_shelter_info_footer(ordered))

    uids = ", ".join(pet.uid for pet in ordered)
    lines.extend(["", f"<!-- pet-uids: {uids} -->"])
    return "\n".join(lines)


def format_issue_body(pets: list[Pet]) -> str:
    """Render a single issue body covering one or multiple pets (priority first).

    Automatically compacts non-priority cards if a large digest would approach
    GitHub's 65,536-character Issue body limit.
    """
    priority_pets = [p for p in pets if p.is_priority]
    other_pets = [p for p in pets if not p.is_priority]

    body = _build_body(priority_pets, other_pets, compact_other=False, omit_other_cards=False)
    if len(body) <= MAX_ISSUE_BODY_CHARS:
        return body

    body = _build_body(priority_pets, other_pets, compact_other=True, omit_other_cards=False)
    if len(body) <= MAX_ISSUE_BODY_CHARS:
        return body

    body = _build_body(priority_pets, other_pets, compact_other=True, omit_other_cards=True)
    if len(body) <= 65000:
        return body
    return body[:64950] + "\n\n_(Truncated to fit GitHub Issue size limit.)_"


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

