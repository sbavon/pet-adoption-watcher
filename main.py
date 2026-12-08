#!/usr/bin/env python3
"""Entry point for the multi-shelter pet adoption watcher."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.config import load_config
from src.filters import is_priority_pet, matches_criteria
from src.models import Pet
from src.notifiers import build_notifiers
from src.providers import build_provider
from src.providers.base import ShelterProvider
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
    parser.add_argument(
        "--seed-state",
        action="store_true",
        help="Record all currently matching active pets in seen_pets.json without sending alerts.",
    )
    parser.add_argument(
        "--shelters",
        default="",
        help="Optional comma-separated shelter IDs to include for this run (default: all enabled).",
    )
    parser.add_argument(
        "--cities",
        default="",
        help="Optional comma-separated city names to include for this run (e.g. Bellevue,Woodinville).",
    )
    return parser.parse_args(argv)


def _norm_key(name: str | None, city: str | None) -> tuple[str, str]:
    return ((name or "").strip().lower(), (city or "").strip().lower())


def sort_pets_for_alert(pets: list[Pet]) -> list[Pet]:
    """Order alerts so priority (orange) cats always appear at the top.

    Order:
      1. Priority matches before non-priority matches
      2. New arrivals before photo-added updates
      3. Shelter name, then pet name alphabetically
    """
    return sorted(
        pets,
        key=lambda p: (
            0 if p.is_priority else 1,
            0 if p.alert_reason == "new" else 1,
            p.source_name.lower(),
            p.name.lower(),
        ),
    )


def filter_cross_source_duplicates(
    pets: list[Pet],
    dedupe_sources: set[str],
    direct_matches: list[Pet],
    store: SeenPetsStore,
    shelter_cities: dict[str, str],
) -> tuple[list[Pet], int]:
    """Skip aggregator pets whose (name, city) already exists in direct shelters."""
    if not dedupe_sources:
        return pets, 0

    known_keys: set[tuple[str, str]] = set()
    for direct_pet in direct_matches:
        if direct_pet.source_id in dedupe_sources:
            city = direct_pet.city or shelter_cities.get(direct_pet.source_id, "")
            known_keys.add(_norm_key(direct_pet.name, city))

    for entry in store.seen.values():
        src_id = str(entry.get("source_id", ""))
        if src_id in dedupe_sources:
            city = str(entry.get("city") or shelter_cities.get(src_id, ""))
            known_keys.add(_norm_key(str(entry.get("name", "")), city))

    kept: list[Pet] = []
    skipped = 0
    for pet in pets:
        key = _norm_key(pet.name, pet.city)
        if key[0] and key in known_keys:
            skipped += 1
        else:
            kept.append(pet)
    return kept, skipped


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_config(Path(args.config))
    store = SeenPetsStore(Path(args.state))

    only_shelters = {s.strip() for s in args.shelters.split(",") if s.strip()}
    only_cities = {c.strip().lower() for c in args.cities.split(",") if c.strip()}

    shelter_cities = {
        s.id: str(s.config.get("city", "")) for s in config.shelters if s.config.get("city")
    }

    providers_by_id: dict[str, ShelterProvider] = {}
    shelters_by_id = {s.id: s for s in config.shelters}
    checked_source_ids: set[str] = set()
    all_matches: list[Pet] = []
    shelter_errors = 0

    for shelter in config.shelters:
        if not shelter.enabled:
            print(f"[skip] {shelter.name} ({shelter.id}) is disabled")
            continue
        if only_shelters and shelter.id not in only_shelters:
            print(f"[skip] {shelter.name} ({shelter.id}) excluded by --shelters")
            continue

        if only_cities and "cities" in shelter.config:
            shelter.config["cities"] = sorted(only_cities)

        print(f"[check] Fetching adoptable pets from {shelter.name} ({shelter.provider})...")
        try:
            provider = build_provider(shelter)
            providers_by_id[shelter.id] = provider
            pets = provider.fetch_pets(config.criteria)
        except Exception as exc:  # noqa: BLE001
            shelter_errors += 1
            print(f"[error] Failed checking {shelter.name}: {exc}", file=sys.stderr)
            continue

        checked_source_ids.add(shelter.id)
        matched = [pet for pet in pets if matches_criteria(pet, config.criteria)]
        if only_cities:
            matched = [
                pet
                for pet in matched
                if (pet.city or shelter_cities.get(pet.source_id, "")).strip().lower() in only_cities
            ]
        for pet in matched:
            pet.is_priority = is_priority_pet(pet, config.criteria)

        dedupe_sources = {
            str(s).strip() for s in shelter.config.get("dedupe_against_sources", []) if str(s).strip()
        }
        deduped = 0
        if dedupe_sources:
            matched, deduped = filter_cross_source_duplicates(
                pets=matched,
                dedupe_sources=dedupe_sources,
                direct_matches=all_matches,
                store=store,
                shelter_cities=shelter_cities,
            )

        priority_in_shelter = sum(1 for p in matched if p.is_priority)
        priority_note = f" ({priority_in_shelter} priority)" if priority_in_shelter else ""
        dedupe_note = f" ({deduped} duplicate(s) skipped)" if deduped else ""
        print(
            f"[info] {shelter.name}: scanned {len(pets)} pet(s), "
            f"{len(matched)} match(es) criteria{priority_note}{dedupe_note}."
        )
        all_matches.extend(matched)

    if args.ignore_state or args.seed_state:
        pets_to_alert: list[Pet] = []
        for pet in all_matches:
            if store.is_stale(pet.uid):
                continue
            if (
                config.criteria.require_photo_for_non_priority
                and not pet.is_priority
                and not pet.photo_url
            ):
                continue
            pet.alert_reason = "new"
            pets_to_alert.append(pet)
    else:
        pets_to_alert = []
        skipped_no_photo = 0
        for pet in all_matches:
            if (
                config.criteria.require_photo_for_non_priority
                and not pet.is_priority
                and not pet.photo_url
            ):
                skipped_no_photo += 1
                continue
            if not store.is_seen(pet.uid):
                pet.alert_reason = "new"
                pets_to_alert.append(pet)
            elif store.needs_photo_alert(pet):
                pet.alert_reason = "photo_added"
                pets_to_alert.append(pet)
        if skipped_no_photo:
            print(
                f"[info] Waiting on photo for {skipped_no_photo} non-priority pet(s) "
                "(will alert once photo is uploaded)."
            )

    # Validate/enrich only candidates that will be alerted or seeded
    confirmed_stale: list[Pet] = []
    deferred_unverified: list[Pet] = []
    if pets_to_alert:
        validated: list[Pet] = []
        by_source: dict[str, list[Pet]] = {}
        for pet in pets_to_alert:
            by_source.setdefault(pet.source_id, []).append(pet)
        for source_id, group in by_source.items():
            provider = providers_by_id.get(source_id)
            if provider is None:
                validated.extend(group)
                continue
            outcome = provider.validate_candidates_detailed(group)
            validated.extend(outcome.active)
            confirmed_stale.extend(outcome.stale)

            shelter_cfg = shelters_by_id[source_id].config if source_id in shelters_by_id else {}
            max_defers = int(shelter_cfg.get("max_unverified_defers", 1))
            for pet in outcome.unverified:
                if args.ignore_state or args.seed_state:
                    validated.append(pet)
                    continue
                prev_attempts = store.unverified_attempts(pet.uid)
                if prev_attempts < max_defers:
                    deferred_unverified.append(pet)
                    print(
                        f"[defer-unverified] {pet.name} ({pet.pet_id}) detail page unverified "
                        f"(attempt {prev_attempts + 1}/{max_defers}); retrying next run"
                    )
                else:
                    print(
                        f"[promote-unverified] {pet.name} ({pet.pet_id}) still listed after "
                        f"{prev_attempts} deferred check(s); alerting now"
                    )
                    validated.append(pet)
        pets_to_alert = sort_pets_for_alert(validated)

    priority_count = sum(1 for p in pets_to_alert if p.is_priority)
    new_count = sum(1 for p in pets_to_alert if p.alert_reason == "new")
    photo_count = sum(1 for p in pets_to_alert if p.alert_reason == "photo_added")

    if args.seed_state:
        for pet in pets_to_alert:
            store.mark_seen(pet)
        for pet in confirmed_stale:
            store.mark_stale(pet)
        store.save()
        print(
            f"[seed] Recorded {len(pets_to_alert)} active match(es) "
            f"({priority_count} priority) and {len(confirmed_stale)} stale listing(s) "
            f"into {args.state} without sending alerts."
        )
    elif args.ignore_state:
        print(
            f"[summary] Total matches: {len(all_matches)} | "
            f"Sending sample alert for {len(pets_to_alert)} active match(es) "
            f"({priority_count} priority) (--ignore-state)"
        )
    else:
        extras = []
        if confirmed_stale:
            extras.append(f"Stale skipped: {len(confirmed_stale)}")
        if deferred_unverified:
            extras.append(f"Deferred: {len(deferred_unverified)}")
        extra_str = (" | " + " | ".join(extras)) if extras else ""
        print(
            f"[summary] Total matches: {len(all_matches)} | "
            f"New: {new_count} | Photo added: {photo_count} | Priority: {priority_count}{extra_str}"
        )

    if not args.seed_state:
        if pets_to_alert:
            notifiers = build_notifiers(config.notifiers, dry_run=args.dry_run)
            for notifier in notifiers:
                notifier.notify(pets_to_alert)
        else:
            print("[summary] No new matching pets or newly added photos found.")

        if not args.dry_run and not args.ignore_state:
            state_dirty = False
            for pet in pets_to_alert:
                store.mark_seen(pet)
                state_dirty = True
            for pet in confirmed_stale:
                store.mark_stale(pet)
                state_dirty = True
            for pet in deferred_unverified:
                store.record_unverified(pet)
                state_dirty = True
            if not only_cities and store.prune_pending(
                checked_source_ids=checked_source_ids,
                current_uids={p.uid for p in all_matches},
            ):
                state_dirty = True
            if state_dirty:
                store.save()
                print(
                    f"[state] Saved state updates to {args.state} "
                    f"(alerted: {len(pets_to_alert)}, stale: {len(confirmed_stale)}, "
                    f"deferred: {len(deferred_unverified)})"
                )

    # Fail workflow only if every enabled shelter errored
    enabled_count = sum(1 for s in config.shelters if s.enabled)
    if enabled_count > 0 and shelter_errors == enabled_count:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
