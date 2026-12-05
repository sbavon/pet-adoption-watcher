#!/usr/bin/env python3
"""Entry point for the multi-shelter pet adoption watcher."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.config import load_config
from src.filters import matches_criteria
from src.models import Pet
from src.notifiers import build_notifiers
from src.providers import build_provider
from src.state import SeenPetsStore


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check configured animal shelters for matching adoptable pets."
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="Path to watcher configuration JSON (default: config.json)",
    )
    parser.add_argument(
        "--state",
        default="data/seen_pets.json",
        help="Path to persisted seen-pets JSON (default: data/seen_pets.json)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check shelters and print matches without sending alerts or updating state.",
    )
    parser.add_argument(
        "--ignore-state",
        action="store_true",
        help="Send a sample alert for all currently matching pets without updating seen_pets.json.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_config(Path(args.config))
    store = SeenPetsStore(Path(args.state))

    all_matches: list[Pet] = []
    shelter_errors = 0

    for shelter in config.shelters:
        if not shelter.enabled:
            print(f"[skip] {shelter.name} ({shelter.id}) is disabled")
            continue

        print(f"[check] Fetching adoptable pets from {shelter.name} ({shelter.provider})...")
        try:
            provider = build_provider(shelter)
            pets = provider.fetch_pets(config.criteria)
        except Exception as exc:  # noqa: BLE001
            shelter_errors += 1
            print(f"[error] Failed checking {shelter.name}: {exc}", file=sys.stderr)
            continue

        matched = [pet for pet in pets if matches_criteria(pet, config.criteria)]
        print(
            f"[info] {shelter.name}: scanned {len(pets)} pet(s), "
            f"{len(matched)} match(es) criteria."
        )
        all_matches.extend(matched)

    if args.ignore_state:
        pets_to_alert: list[Pet] = []
        for pet in all_matches:
            pet.alert_reason = "new"
            pets_to_alert.append(pet)
        print(
            f"[summary] Total matches: {len(all_matches)} | "
            f"Sending sample alert for all {len(pets_to_alert)} match(es) (--ignore-state)"
        )
    else:
        pets_to_alert = []
        new_count = 0
        photo_count = 0
        for pet in all_matches:
            if not store.is_seen(pet.uid):
                pet.alert_reason = "new"
                pets_to_alert.append(pet)
                new_count += 1
            elif store.needs_photo_alert(pet):
                pet.alert_reason = "photo_added"
                pets_to_alert.append(pet)
                photo_count += 1
        print(
            f"[summary] Total matches: {len(all_matches)} | "
            f"New: {new_count} | Photo added: {photo_count}"
        )

    if pets_to_alert:
        notifiers = build_notifiers(config.notifiers, dry_run=args.dry_run)
        for notifier in notifiers:
            notifier.notify(pets_to_alert)

        if not args.dry_run and not args.ignore_state:
            for pet in pets_to_alert:
                store.mark_seen(pet)
            store.save()
            print(f"[state] Updated state for {len(pets_to_alert)} pet(s) in {args.state}")
    else:
        print("[summary] No new matching pets or newly added photos found.")

    # Fail workflow only if every enabled shelter errored
    enabled_count = sum(1 for s in config.shelters if s.enabled)
    if enabled_count > 0 and shelter_errors == enabled_count:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
