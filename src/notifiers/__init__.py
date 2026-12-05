"""Notifier builder combining all enabled & configured channels."""

from __future__ import annotations

from typing import Any

from .base import Notifier
from .console import ConsoleNotifier
from .github_issue import GitHubIssueNotifier
from .ntfy import NtfyNotifier
from .webhook import DiscordWebhookNotifier, SlackWebhookNotifier


def build_notifiers(config: dict[str, dict[str, Any]], dry_run: bool = False) -> list[Notifier]:
    """Instantiate enabled alert channels."""
    notifiers: list[Notifier] = [ConsoleNotifier()]
    if dry_run:
        return notifiers

    if config.get("github_issues", {}).get("enabled", True):
        gh = GitHubIssueNotifier(config.get("github_issues", {}))
        if gh.is_configured():
            notifiers.append(gh)

    if config.get("ntfy", {}).get("enabled", True):
        ntfy = NtfyNotifier(config.get("ntfy", {}))
        if ntfy.is_configured():
            notifiers.append(ntfy)

    if config.get("discord", {}).get("enabled", True):
        discord = DiscordWebhookNotifier(config.get("discord", {}))
        if discord.is_configured():
            notifiers.append(discord)

    if config.get("slack", {}).get("enabled", True):
        slack = SlackWebhookNotifier(config.get("slack", {}))
        if slack.is_configured():
            notifiers.append(slack)

    return notifiers
