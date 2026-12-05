"""GitHub Issue notifier — opens a formatted issue per newly matched pet.

Because GitHub emails repository owners/watchers when new issues are created,
this provides free, zero-secret email notifications out of the box.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from ..models import Pet
from .base import Notifier


def format_issue_title(pet: Pet) -> str:
    color = pet.color.title() if pet.color else "Orange"
    age = pet.age_text or "Under 1 year"
    return f"🐱 [{pet.source_name}] {pet.name} — {age}, {color}"


def format_issue_body(pet: Pet) -> str:
    lines: list[str] = []
    if pet.photo_url:
        lines.append(f"![{pet.name}]({pet.photo_url})")
        lines.append("")

    lines.extend(
        [
            f"### {pet.name} (`{pet.pet_id}`)",
            "",
            "| Field | Details |",
            "| --- | --- |",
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

    lines.extend(["", f"<!-- pet-uid: {pet.uid} -->"])
    return "\n".join(lines)


class GitHubIssueNotifier(Notifier):
    """Creates GitHub Issues using the built-in GITHUB_TOKEN in GitHub Actions."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.token = os.environ.get("GITHUB_TOKEN", "").strip()
        self.repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
        self.base_labels = list(config.get("labels", ["new-match"]))

    def is_configured(self) -> bool:
        return bool(self.token and self.repo)

    def notify(self, pets: list[Pet]) -> None:
        if not self.is_configured():
            return

        api_url = f"https://api.github.com/repos/{self.repo}/issues"
        for pet in pets:
            labels = list(dict.fromkeys([*self.base_labels, pet.source_id.replace("_", "-")]))
            payload = {
                "title": format_issue_title(pet),
                "body": format_issue_body(pet),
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
                    print(f"[github-issue] Opened #{created.get('number')}: {created.get('html_url')}")
            except urllib.error.HTTPError as err:
                body = err.read().decode("utf-8", errors="ignore")
                raise RuntimeError(
                    f"GitHub API error {err.code} creating issue for {pet.uid}: {body}"
                ) from err
