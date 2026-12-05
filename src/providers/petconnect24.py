"""24Petconnect (PetPoint / Petango) shelter provider.

Works for Seattle Humane (shelter_code: "PP1141") and any other shelter that
publishes adoptable animals to 24petconnect.com.
"""

from __future__ import annotations

import html as html_lib
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from ..age_parser import parse_age_months
from ..filters import matches_basic_criteria
from ..models import Pet, SearchCriteria
from .base import ShelterProvider

BASE_URL = "https://24petconnect.com"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_COUNT_RE = re.compile(r'id="AnimalCountHeader"[^>]*>\s*Animals:\s*(\d+)\s*-\s*(\d+)\s*of\s*(\d+)', re.I)
_PID_RE = re.compile(r'id="Result_([^"]+)"')
_IMG_RE = re.compile(r'<img\s+[^>]*src="([^"]+)"', re.I)
_FIELD_RE = {
    "name": re.compile(r'class="text_Name results"[^>]*>(.*?)</span>', re.S | re.I),
    "gender": re.compile(r'class="text_Gender results"[^>]*>(.*?)</span>', re.S | re.I),
    "breed": re.compile(r'class="text_Breed results"[^>]*>(.*?)</span>', re.S | re.I),
    "animal_type": re.compile(r'class="text_Animaltype results"[^>]*>(.*?)</span>', re.S | re.I),
    "age": re.compile(r'class="text_Age results"[^>]*>(.*?)</span>', re.S | re.I),
    "brought": re.compile(r'class="text_Broughttotheshelter results"[^>]*>(.*?)</span>', re.S | re.I),
}
_DETAIL_DESC_RE = re.compile(
    r'class="text_Description details"[^>]*>(.*?)</span>', re.S | re.I
)
_DETAIL_AGE_RE = re.compile(
    r'class="text_Age details"[^>]*>(.*?)</span>', re.S | re.I
)
_COLOR_CLAUSE_RE = re.compile(
    r"I am an?\s+(?:spayed\s+|neutered\s+|unaltered\s+)?(?:female|male),\s*([^.]+?)\.",
    re.I,
)
_TAG_RE = re.compile(r"<[^>]+>")


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"<br\s*/?>", " ", raw, flags=re.I)
    text = _TAG_RE.sub("", text)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _normalize_photo_url(url: str | None) -> Optional[str]:
    if not url:
        return None
    lower = url.lower()
    if "no_pic" in lower or "photo-not-available" in lower:
        return None
    if url.startswith("/"):
        return f"{BASE_URL}{url}"
    return url


def extract_color_from_description(description: str, breed: str = "") -> str:
    """Extract coat color from a 24Petconnect detail description.

    Example description:
        'My name is Kurama. I am a female, orange Domestic Shorthair mix.'
        -> 'orange'
        'My name is Serena. I am a female, white and orange Domestic Shorthair mix.'
        -> 'white and orange'
    """
    match = _COLOR_CLAUSE_RE.search(description)
    if not match:
        return ""

    clause = match.group(1).strip()

    # Strip trailing breed name if present (case-insensitive)
    if breed:
        breed_clean = breed.strip()
        if breed_clean and clause.lower().endswith(breed_clean.lower()):
            color_part = clause[: len(clause) - len(breed_clean)].strip(" ,;-")
            if color_part:
                return color_part

    # Fallback: strip common breed phrases if exact breed didn't match
    fallback = re.sub(
        r"\b(?:domestic\s+(?:shorthair|mediumhair|longhair)|american\s+shorthair|siamese|persian|maine\s+coon|mix)\b.*$",
        "",
        clause,
        flags=re.I,
    ).strip(" ,;-")
    return fallback or clause


def _http_get(url: str, timeout: int = 20, retries: int = 2) -> str:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            last_err = err
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}") from last_err


class PetConnect24Provider(ShelterProvider):
    """Fetches adoptable pets from a 24Petconnect shelter page and detail pages."""

    def fetch_pets(self, criteria: SearchCriteria) -> list[Pet]:
        cfg = self.shelter.config
        shelter_code = cfg["shelter_code"]
        animal_types = cfg.get("animal_types") or [s.upper() for s in criteria.species] or ["CAT"]
        detail_url_template = cfg.get("detail_url_template")
        shelter_info = cfg.get("shelter_info")
        city = cfg.get("city")

        candidates: dict[str, Pet] = {}
        for animal_type in animal_types:
            for pet in self._fetch_listing_pages(
                shelter_code=shelter_code,
                animal_type=animal_type,
                detail_url_template=detail_url_template,
                shelter_info=shelter_info,
                city=city,
            ):
                candidates[pet.pet_id] = pet

        # Only fetch detail pages (for coat color) for pets matching basic criteria
        to_enrich = [
            pet for pet in candidates.values() if matches_basic_criteria(pet, criteria)
        ]

        if to_enrich:
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = {
                    pool.submit(self._enrich_from_detail, shelter_code, pet): pet
                    for pet in to_enrich
                }
                for future in as_completed(futures):
                    pet = futures[future]
                    try:
                        future.result()
                    except Exception as exc:  # noqa: BLE001
                        print(f"[warn] Failed to enrich {pet.uid}: {exc}")

        return list(candidates.values())

    def _fetch_listing_pages(
        self,
        shelter_code: str,
        animal_type: str,
        detail_url_template: Optional[str],
        shelter_info: Optional[str],
        city: Optional[str] = None,
    ) -> list[Pet]:
        pets: list[Pet] = []
        index = 0
        seen_ids: set[str] = set()

        while True:
            url = f"{BASE_URL}/{shelter_code}?at={animal_type}"
            if index > 0:
                url += f"&index={index}"

            page_html = _http_get(url)
            page_pets = self._parse_listing_page(
                page_html=page_html,
                shelter_code=shelter_code,
                default_species=animal_type.lower(),
                detail_url_template=detail_url_template,
                shelter_info=shelter_info,
                city=city,
            )

            new_on_page = 0
            for pet in page_pets:
                if pet.pet_id not in seen_ids:
                    seen_ids.add(pet.pet_id)
                    pets.append(pet)
                    new_on_page += 1

            count_match = _COUNT_RE.search(page_html)
            if count_match:
                end_idx = int(count_match.group(2))
                total = int(count_match.group(3))
                if end_idx >= total or new_on_page == 0:
                    break
                index = end_idx
            else:
                break

        return pets

    def _parse_listing_page(
        self,
        page_html: str,
        shelter_code: str,
        default_species: str,
        detail_url_template: Optional[str],
        shelter_info: Optional[str],
        city: Optional[str] = None,
    ) -> list[Pet]:
        blocks = re.split(r'<div\s+class="gridResult"', page_html)[1:]
        results: list[Pet] = []

        for block in blocks:
            pid_m = _PID_RE.search(block)
            if not pid_m:
                continue
            pet_id = pid_m.group(1).strip()

            raw_name = _clean_text(_match_group(_FIELD_RE["name"], block))
            # Strip trailing "(62161167)" appended by 24Petconnect
            name = re.sub(rf"\s*\({re.escape(pet_id)}\)\s*$", "", raw_name).strip() or pet_id

            gender = _clean_text(_match_group(_FIELD_RE["gender"], block)).lower() or "unknown"
            breed = _clean_text(_match_group(_FIELD_RE["breed"], block))
            species = (
                _clean_text(_match_group(_FIELD_RE["animal_type"], block)).lower()
                or default_species
            )
            age_text = _clean_text(_match_group(_FIELD_RE["age"], block))
            brought_date = _clean_text(_match_group(_FIELD_RE["brought"], block)) or None
            img_m = _IMG_RE.search(block)
            photo_url = _normalize_photo_url(img_m.group(1).strip() if img_m else None)

            petconnect_url = f"{BASE_URL}/DetailsMain/{shelter_code}/{pet_id}"
            primary_url = (
                detail_url_template.format(pet_id=pet_id, shelter_code=shelter_code)
                if detail_url_template
                else petconnect_url
            )
            secondary_url = petconnect_url if primary_url != petconnect_url else None

            results.append(
                Pet(
                    source_id=self.shelter.id,
                    source_name=self.shelter.name,
                    pet_id=pet_id,
                    name=name,
                    species=species,
                    sex=gender,
                    age_text=age_text,
                    age_months=parse_age_months(age_text),
                    breed=breed,
                    color="",
                    url=primary_url,
                    secondary_url=secondary_url,
                    photo_url=photo_url,
                    brought_date=brought_date,
                    shelter_info=shelter_info,
                    city=city,
                )
            )

        return results

    def _enrich_from_detail(self, shelter_code: str, pet: Pet) -> None:
        detail_url = f"{BASE_URL}/DetailsMain/{shelter_code}/{pet.pet_id}"
        detail_html = _http_get(detail_url)

        desc_raw = _match_group(_DETAIL_DESC_RE, detail_html)
        description = _clean_text(desc_raw)
        if description:
            pet.description = description
            pet.color = extract_color_from_description(description, breed=pet.breed)

        # Fill age if missing on card
        if pet.age_months is None:
            age_raw = _clean_text(_match_group(_DETAIL_AGE_RE, detail_html))
            if age_raw:
                pet.age_text = pet.age_text or age_raw
                pet.age_months = parse_age_months(age_raw)


def _match_group(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text)
    return match.group(1) if match else ""
