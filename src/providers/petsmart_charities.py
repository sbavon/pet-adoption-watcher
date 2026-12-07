"""PetSmart Charities (Adopt-a-Pet) regional provider.

Queries https://petsmartcharities.org/adopt-a-pet/find-a-pet with native filters
for species, sex, age category, and coat color, then filters results to a
configured list of target cities (e.g., Bellevue, Woodinville, and broader
Eastside WA).

This single provider covers PetSmart Adoption Centers (such as PetSmart
Woodinville / Purrfectly Paired Cat Rescue and PetSmart Bellevue Overlake
partner rescues) as well as nearby Eastside partner shelters like Homeward Pet
and MEOW Cat Rescue.
"""

from __future__ import annotations

import html as html_lib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from ..models import Pet, SearchCriteria
from .base import ShelterProvider, ValidationResult

SEARCH_URL = "https://petsmartcharities.org/adopt-a-pet/find-a-pet"
DETAIL_URL_PREFIX = "https://petsmartcharities.org/adopt-a-pet/find-a-pet/results"
ADOPTAPET_URL_PREFIX = "https://www.adoptapet.com/pet"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Default Adopt-a-Pet / PetSmart Charities cat color_id mappings for orange coats
DEFAULT_COLOR_IDS: dict[str, str] = {
    "54": "orange or red",
    "55": "orange or red tabby",
}

# Approximate numeric age (in months) for PetSmart Charities age categories
_AGE_CATEGORY_MONTHS: dict[str, tuple[str, float]] = {
    "kitten": ("Kitten", 4.0),
    "young": ("Young", 9.0),
    "adult": ("Adult", 36.0),
    "senior": ("Senior", 96.0),
}

_CARD_SPLIT_RE = re.compile(r'<div\s+class="adopt-a-pet-item\s+pet-id-(\d+)\b', re.I)
_IMG_RE = re.compile(r'<img[^>]*src="([^"]+)"', re.I)
_NAME_RE = re.compile(r'class="find-a-pet-link[^"]*"[^>]*>(.*?)</a>', re.S | re.I)
_BREED_RE = re.compile(r'class="aap-pet-breed[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
_LOC_RE = re.compile(r'class="aap-location[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
_DETAIL_HEADING_NAME_RE = re.compile(
    r"Hi,\s*I'm</span>\s*<span[^>]*class=\"heading-1[^\"]*\"[^>]*>(.*?)</span>",
    re.S | re.I,
)
_DETAIL_RESCUE_RE = re.compile(
    r"Currently Located At</dt>\s*<dd>\s*<span[^>]*>(.*?)</span>",
    re.S | re.I,
)
_TAG_RE = re.compile(r"<[^>]+>")


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    text = _TAG_RE.sub("", raw)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _normalize_photo_url(url: str | None) -> Optional[str]:
    if not url:
        return None
    lower = url.lower()
    # Adopt-a-Pet uses /no-id when a pet has no uploaded photo yet
    if lower.endswith("/no-id") or "no-id?" in lower or "nopetphoto" in lower:
        return None
    return url


def parse_location_city_state(location_text: str) -> tuple[str, str]:
    """Parse 'BELLEVUE WA' or 'Kirkland, WA' into ('Bellevue', 'WA')."""
    cleaned = _clean_text(location_text).replace(",", " ")
    parts = cleaned.split()
    if len(parts) >= 2 and len(parts[-1]) == 2 and parts[-1].isalpha():
        state = parts[-1].upper()
        city = " ".join(parts[:-1]).title()
        return city, state
    return cleaned.title(), ""


def classify_detail_html(detail_html: str) -> tuple[str, Optional[str]]:
    """Classify a PetSmart Charities detail page response.

    Returns:
        (status, rescue_name) where status is one of:
        - "stale": unpopulated template ("Hi, I'm" + empty heading span) -> already adopted.
        - "active": populated detail page with pet name and optional rescue name.
        - "unverified": cookie interstitial or non-detail HTML -> cannot confirm active/stale.
    """
    heading_m = _DETAIL_HEADING_NAME_RE.search(detail_html)
    if heading_m:
        heading_name = _clean_text(heading_m.group(1))
        if not heading_name:
            return "stale", None
        rescue_m = _DETAIL_RESCUE_RE.search(detail_html)
        rescue = _clean_text(rescue_m.group(1)).strip(" ,") if rescue_m else ""
        return "active", (rescue or None)
    return "unverified", None


def inspect_detail_html(detail_html: str) -> tuple[bool, Optional[str]]:
    """Backward-compatible helper returning (is_stale_adopted, rescue_name)."""
    status, rescue = classify_detail_html(detail_html)
    return status == "stale", rescue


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


class PetSmartCharitiesProvider(ShelterProvider):
    """Fetches adoptable pets from PetSmart Charities Find-a-Pet search pages."""

    def fetch_pets(self, criteria: SearchCriteria) -> list[Pet]:
        cfg = self.shelter.config
        zip_code = str(cfg.get("zip_code", "98007"))
        geo_range = str(cfg.get("geo_range", "35"))
        species = str(cfg.get("species", "cat")).lower()
        ages = [str(a).lower() for a in cfg.get("ages", ["kitten", "young"])]
        color_ids: dict[str, str] = dict(cfg.get("color_ids", DEFAULT_COLOR_IDS))
        include_all_colors = bool(cfg.get("include_all_colors", False))
        allowed_cities = {c.strip().lower() for c in cfg.get("cities", []) if c.strip()}
        required_state = str(cfg.get("state", "WA")).strip().upper()
        shelter_info = cfg.get("shelter_info")
        max_pages = int(cfg.get("max_pages", 5))

        sex_param = ""
        if len(criteria.sex) == 1:
            if criteria.sex[0] == "female":
                sex_param = "f"
            elif criteria.sex[0] == "male":
                sex_param = "m"

        # Pass 1: query explicit color_ids first (e.g. orange/red) so priority colors are tagged
        # before the catch-all pass, and prefer earlier age categories (kitten before young).
        results_by_id: dict[str, Pet] = {}

        for age_cat in ages:
            for color_id, color_label in color_ids.items():
                page_pets = self._fetch_search(
                    zip_code=zip_code,
                    geo_range=geo_range,
                    species=species,
                    sex_param=sex_param,
                    age_cat=age_cat,
                    color_id=str(color_id),
                    color_label=color_label,
                    allowed_cities=allowed_cities,
                    required_state=required_state,
                    shelter_info=shelter_info,
                    max_pages=max_pages,
                )
                for pet in page_pets:
                    if pet.pet_id not in results_by_id:
                        results_by_id[pet.pet_id] = pet

        # Pass 2: optionally fetch all remaining coat colors without overriding Pass 1 tags
        if include_all_colors or not color_ids:
            for age_cat in ages:
                page_pets = self._fetch_search(
                    zip_code=zip_code,
                    geo_range=geo_range,
                    species=species,
                    sex_param=sex_param,
                    age_cat=age_cat,
                    color_id="",
                    color_label="other",
                    allowed_cities=allowed_cities,
                    required_state=required_state,
                    shelter_info=shelter_info,
                    max_pages=max_pages,
                )
                for pet in page_pets:
                    if pet.pet_id not in results_by_id:
                        results_by_id[pet.pet_id] = pet

        return list(results_by_id.values())

    def validate_candidates_detailed(self, pets: list[Pet]) -> ValidationResult:
        """Classify candidates into active, stale/already-adopted, or unverified in parallel."""
        if not pets or not bool(self.shelter.config.get("validate_details", True)):
            return ValidationResult(active=list(pets))

        def _validate_one(pet: Pet) -> tuple[str, Pet]:
            try:
                detail_html = _http_get(f"{DETAIL_URL_PREFIX}/{pet.pet_id}")
                status, rescue_name = classify_detail_html(detail_html)
                if status == "stale":
                    print(
                        f"[skip-stale] {pet.name} ({pet.pet_id}) appears already adopted "
                        "on PetSmart Charities/Adopt-a-Pet"
                    )
                    return "stale", pet
                if status == "active":
                    if rescue_name:
                        loc_suffix = f" ({pet.city}, WA)" if pet.city else ""
                        pet.source_name = f"{rescue_name}{loc_suffix}"
                    return "active", pet
                return "unverified", pet
            except Exception as exc:  # noqa: BLE001
                print(f"[warn] Could not validate detail page for {pet.uid}: {exc}")
                return "unverified", pet

        with ThreadPoolExecutor(max_workers=5) as pool:
            outcomes = list(pool.map(_validate_one, pets))

        result = ValidationResult()
        for status, pet in outcomes:
            if status == "active":
                result.active.append(pet)
            elif status == "stale":
                result.stale.append(pet)
            else:
                result.unverified.append(pet)
        return result

    def _fetch_search(
        self,
        zip_code: str,
        geo_range: str,
        species: str,
        sex_param: str,
        age_cat: str,
        color_id: str,
        color_label: str,
        allowed_cities: set[str],
        required_state: str,
        shelter_info: Optional[str],
        max_pages: int,
    ) -> list[Pet]:
        pets: list[Pet] = []
        seen_ids: set[str] = set()

        for page_num in range(1, max_pages + 1):
            params: dict[str, str] = {
                "species": species,
                "city_or_zip": zip_code,
                "geo_range": geo_range,
                "age": age_cat,
            }
            if color_id:
                params["color_id"] = color_id
            if sex_param:
                params["sex"] = sex_param
            if page_num > 1:
                params["page_number"] = str(page_num)

            url = f"{SEARCH_URL}?{urllib.parse.urlencode(params)}"
            page_html = _http_get(url)
            page_items = self.parse_listing_page(
                page_html=page_html,
                species=species,
                sex=("female" if sex_param == "f" else "male" if sex_param == "m" else "unknown"),
                age_cat=age_cat,
                color_label=color_label,
                allowed_cities=allowed_cities,
                required_state=required_state,
                shelter_info=shelter_info,
            )

            new_on_page = 0
            for pet in page_items:
                if pet.pet_id not in seen_ids:
                    seen_ids.add(pet.pet_id)
                    pets.append(pet)
                    new_on_page += 1

            # Stop if no next page link is present or no new pets appeared
            next_marker = f"page_number={page_num + 1}"
            if next_marker not in page_html or new_on_page == 0:
                break

        return pets

    def parse_listing_page(
        self,
        page_html: str,
        species: str,
        sex: str,
        age_cat: str,
        color_label: str,
        allowed_cities: set[str],
        required_state: str,
        shelter_info: Optional[str],
    ) -> list[Pet]:
        parts = _CARD_SPLIT_RE.split(page_html)
        # re.split with 1 capturing group produces: [prefix, id1, block1, id2, block2, ...]
        if len(parts) < 3:
            return []

        age_label, age_months = _AGE_CATEGORY_MONTHS.get(age_cat, (age_cat.title(), 6.0))
        results: list[Pet] = []

        for idx in range(1, len(parts) - 1, 2):
            pet_id = parts[idx].strip()
            block = parts[idx + 1]

            name_m = _NAME_RE.search(block)
            name = _clean_text(name_m.group(1) if name_m else "") or pet_id

            breed_m = _BREED_RE.search(block)
            breed = _clean_text(breed_m.group(1) if breed_m else "")

            loc_m = _LOC_RE.search(block)
            raw_loc = _clean_text(loc_m.group(1) if loc_m else "")
            city, state = parse_location_city_state(raw_loc)

            if required_state and state and state != required_state:
                continue
            if allowed_cities and city.lower() not in allowed_cities:
                continue

            img_m = _IMG_RE.search(block)
            photo_url = _normalize_photo_url(img_m.group(1).strip() if img_m else None)

            loc_display = f"{city}, {state}" if city and state else (city or raw_loc)
            source_name = (
                f"{self.shelter.name} ({loc_display})" if loc_display else self.shelter.name
            )

            results.append(
                Pet(
                    source_id=self.shelter.id,
                    source_name=source_name,
                    pet_id=pet_id,
                    name=name,
                    species=species,
                    sex=sex,
                    age_text=age_label,
                    age_months=age_months,
                    breed=breed,
                    color=color_label,
                    url=f"{ADOPTAPET_URL_PREFIX}/{pet_id}",
                    photo_url=photo_url,
                    shelter_info=shelter_info,
                    city=city or None,
                )
            )

        return results
