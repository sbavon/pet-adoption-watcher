"""Unit tests for pet-adoption-watcher."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.age_parser import parse_age_months
from src.filters import matches_color_criteria, matches_criteria
from src.models import Pet, SearchCriteria
from src.providers.petconnect24 import extract_color_from_description
from src.state import SeenPetsStore


class TestAgeParser(unittest.TestCase):
    def test_months_and_years(self) -> None:
        self.assertEqual(parse_age_months("7 months old"), 7.0)
        self.assertEqual(parse_age_months("1 month old"), 1.0)
        self.assertEqual(parse_age_months("1 year old"), 12.0)
        self.assertEqual(parse_age_months("1 year, 1 month old"), 13.0)
        self.assertEqual(parse_age_months("8 years old"), 96.0)

    def test_weeks_and_days(self) -> None:
        weeks_8 = parse_age_months("8 weeks old")
        self.assertIsNotNone(weeks_8)
        self.assertLess(weeks_8, 2.0)
        days_20 = parse_age_months("20 days old")
        self.assertIsNotNone(days_20)
        self.assertLess(days_20, 1.0)

    def test_unknown(self) -> None:
        self.assertIsNone(parse_age_months(""))
        self.assertIsNone(parse_age_months("Unknown"))


class TestColorExtraction(unittest.TestCase):
    def test_petconnect24_descriptions(self) -> None:
        self.assertEqual(
            extract_color_from_description(
                "My name is Kurama. I am a female, orange Domestic Shorthair mix.",
                breed="Domestic Shorthair mix",
            ),
            "orange",
        )
        self.assertEqual(
            extract_color_from_description(
                "My name is Serena. I am a female, white and orange Domestic Shorthair mix.",
                breed="Domestic Shorthair mix",
            ),
            "white and orange",
        )
        self.assertEqual(
            extract_color_from_description(
                "My name is Dolly Purrton. I am a female, grey and orange Domestic Mediumhair mix.",
                breed="Domestic Mediumhair mix",
            ),
            "grey and orange",
        )
        self.assertEqual(
            extract_color_from_description(
                "My name is Hera. I am a female, grey and butterscotch Domestic Shorthair mix.",
                breed="Domestic Shorthair mix",
            ),
            "grey and butterscotch",
        )


class TestFilters(unittest.TestCase):
    def _pet(self, **overrides: object) -> Pet:
        base = dict(
            source_id="seattle_humane",
            source_name="Seattle Humane",
            pet_id="62161167",
            name="Kurama",
            species="cat",
            sex="female",
            age_text="7 months old",
            age_months=7.0,
            breed="Domestic Shorthair mix",
            color="orange",
            url="https://www.seattlehumane.org/pet-detail?pet=62161167",
        )
        base.update(overrides)
        return Pet(**base)  # type: ignore[arg-type]

    def test_matches_orange_female_kitten(self) -> None:
        criteria = SearchCriteria(
            species=["cat"],
            sex=["female"],
            max_age_months=12.0,
            color_keywords=["orange", "ginger", "buff"],
        )
        self.assertTrue(matches_criteria(self._pet(), criteria))
        self.assertFalse(matches_criteria(self._pet(sex="male"), criteria))
        self.assertFalse(matches_criteria(self._pet(age_months=12.0), criteria))
        self.assertFalse(matches_criteria(self._pet(color="black"), criteria))
        self.assertFalse(matches_criteria(self._pet(color="grey and butterscotch"), criteria))

    def test_exclude_color_keywords_for_pure_orange(self) -> None:
        criteria = SearchCriteria(
            color_keywords=["orange", "ginger", "buff"],
            exclude_color_keywords=["white", "grey", "gray", "black", "brown"],
        )
        self.assertTrue(matches_color_criteria("orange", criteria))
        self.assertFalse(matches_color_criteria("white and orange", criteria))
        self.assertFalse(matches_color_criteria("grey and orange", criteria))


class TestSeenState(unittest.TestCase):
    def test_persist_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "seen_pets.json"
            store = SeenPetsStore(state_path)
            pet = Pet(
                source_id="seattle_humane",
                source_name="Seattle Humane",
                pet_id="62161167",
                name="Kurama",
                species="cat",
                sex="female",
                age_text="7 months old",
                age_months=7.0,
                breed="Domestic Shorthair mix",
                color="orange",
                url="https://www.seattlehumane.org/pet-detail?pet=62161167",
            )
            self.assertFalse(store.is_seen(pet.uid))
            store.mark_seen(pet)
            store.save()

            reloaded = SeenPetsStore(state_path)
            self.assertTrue(reloaded.is_seen("seattle_humane:62161167"))

    def test_photo_added_transition_alerts_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "seen_pets.json"
            store = SeenPetsStore(state_path)
            pet_no_photo = Pet(
                source_id="seattle_humane",
                source_name="Seattle Humane",
                pet_id="62168118",
                name="Harley",
                species="cat",
                sex="female",
                age_text="16 weeks old",
                age_months=3.68,
                breed="Domestic Mediumhair mix",
                color="orange",
                url="https://www.seattlehumane.org/pet-detail?pet=62168118",
                photo_url=None,
            )
            store.mark_seen(pet_no_photo)
            first_seen = store.seen[pet_no_photo.uid]["first_seen_utc"]
            store.save()

            # Still no photo -> no follow-up alert
            reloaded = SeenPetsStore(state_path)
            self.assertFalse(reloaded.needs_photo_alert(pet_no_photo))

            # Photo uploaded -> triggers photo alert once
            pet_with_photo = Pet(
                **{**pet_no_photo.__dict__, "photo_url": "https://g.petango.com/photos/337/new.jpg"}
            )
            self.assertTrue(reloaded.needs_photo_alert(pet_with_photo))

            reloaded.mark_seen(pet_with_photo)
            reloaded.save()

            after = SeenPetsStore(state_path)
            self.assertFalse(after.needs_photo_alert(pet_with_photo))
            self.assertTrue(after.has_photo(pet_with_photo.uid))
            self.assertEqual(after.seen[pet_with_photo.uid]["first_seen_utc"], first_seen)
            self.assertIn("photo_added_utc", after.seen[pet_with_photo.uid])


class TestGitHubIssueFormatting(unittest.TestCase):
    def _pet(
        self,
        pet_id: str,
        name: str,
        source_id: str = "seattle_humane",
        source_name: str = "Seattle Humane",
        alert_reason: str = "new",
    ) -> Pet:
        return Pet(
            source_id=source_id,
            source_name=source_name,
            pet_id=pet_id,
            name=name,
            species="cat",
            sex="female",
            age_text="7 months old",
            age_months=7.0,
            breed="Domestic Shorthair mix",
            color="orange",
            url=f"https://www.seattlehumane.org/pet-detail?pet={pet_id}",
            alert_reason=alert_reason,
        )

    def test_single_pet_title_and_body(self) -> None:
        from src.notifiers.github_issue import format_issue_body, format_issue_title

        pet = self._pet("62161167", "Kurama")
        self.assertEqual(
            format_issue_title([pet]),
            "🐱 [Seattle Humane] Kurama — 7 months old, Orange",
        )
        body = format_issue_body([pet])
        self.assertIn("### Kurama (`62161167`)", body)
        self.assertNotIn("Found **", body)
        self.assertIn("<!-- pet-uids: seattle_humane:62161167 -->", body)

        photo_pet = self._pet("62168118", "Harley", alert_reason="photo_added")
        self.assertEqual(
            format_issue_title([photo_pet]),
            "📸 [Seattle Humane] Harley — Photo Added! (7 months old, Orange)",
        )

    def test_combined_digest_single_and_multi_shelter(self) -> None:
        from src.notifiers.github_issue import format_issue_body, format_issue_title

        p1 = self._pet("62161167", "Kurama")
        p2 = self._pet("62168118", "Harley")
        self.assertEqual(
            format_issue_title([p1, p2]),
            "🐱 2 New Matches (Seattle Humane): Kurama, Harley",
        )
        body = format_issue_body([p1, p2])
        self.assertIn("Found **2** matching pet update(s):", body)
        self.assertIn("| **Kurama** |", body)
        self.assertIn("| **Harley** |", body)
        self.assertIn("seattle_humane:62161167, seattle_humane:62168118", body)

        p2_photo = self._pet("62168118", "Harley", alert_reason="photo_added")
        self.assertEqual(
            format_issue_title([p1, p2_photo]),
            "🐱 2 Cat Updates (Seattle Humane): Kurama (New), Harley (Photo Added)",
        )
        self.assertEqual(
            format_issue_title([p2_photo, self._pet("62168032", "Reba", alert_reason="photo_added")]),
            "📸 2 Photos Added (Seattle Humane): Harley, Reba",
        )

        p3 = self._pet("999", "Marmalade", source_id="other_shelter", source_name="Other Shelter")
        self.assertEqual(
            format_issue_title([p1, p3]),
            "🐱 2 New Matches across 2 shelters: Kurama, Marmalade",
        )


class TestPetSmartCharitiesProvider(unittest.TestCase):
    def test_parse_cards_city_filter_and_no_photo(self) -> None:
        from src.models import ShelterConfig
        from src.providers.petsmart_charities import (
            PetSmartCharitiesProvider,
            parse_location_city_state,
        )

        self.assertEqual(parse_location_city_state("BELLEVUE WA"), ("Bellevue", "WA"))
        self.assertEqual(parse_location_city_state("Kirkland, WA"), ("Kirkland", "WA"))

        sample_html = """
        <div class="adopt-a-pet-item pet-id-50206788 relative">
          <img alt="adopt-pet" src="https://media.adoptapet.com/image/upload/f_auto,q_auto/no-id">
          <a class="find-a-pet-link" href="https://petsmartcharities.org/adopt-a-pet/find-a-pet/results/50206788">Harley</a>
          <p>A <span class="aap-pet-breed">Domestic Mediumhair</span> looking for a home in <span class="aap-location">BELLEVUE WA</span></p>
        </div>
        <div class="adopt-a-pet-item pet-id-46995182 relative">
          <img alt="adopt-pet" src="https://media.adoptapet.com/image/upload/f_auto,q_auto/1281066488">
          <a class="find-a-pet-link" href="https://petsmartcharities.org/adopt-a-pet/find-a-pet/results/46995182">Lynley Lou</a>
          <p>A <span class="aap-pet-breed">Domestic Shorthair</span> looking for a home in <span class="aap-location">Kirkland WA</span></p>
        </div>
        <div class="adopt-a-pet-item pet-id-50202146 relative">
          <img alt="adopt-pet" src="https://media.adoptapet.com/image/upload/f_auto,q_auto/1356604759">
          <a class="find-a-pet-link" href="https://petsmartcharities.org/adopt-a-pet/find-a-pet/results/50202146">Freya</a>
          <p>A <span class="aap-pet-breed">Domestic Shorthair</span> looking for a home in <span class="aap-location">Auburn WA</span></p>
        </div>
        """

        shelter = ShelterConfig(
            id="petsmart_charities_eastside",
            name="PetSmart Charities Eastside",
            provider="petsmart_charities",
        )
        provider = PetSmartCharitiesProvider(shelter)
        pets = provider.parse_listing_page(
            page_html=sample_html,
            species="cat",
            sex="female",
            age_cat="kitten",
            color_label="orange or red",
            allowed_cities={"bellevue", "woodinville", "kirkland"},
            required_state="WA",
            shelter_info=None,
        )
        self.assertEqual([p.name for p in pets], ["Harley", "Lynley Lou"])
        self.assertIsNone(pets[0].photo_url)  # /no-id -> None
        self.assertEqual(pets[0].city, "Bellevue")
        self.assertEqual(pets[0].url, "https://www.adoptapet.com/pet/50206788")
        self.assertIsNotNone(pets[1].photo_url)
        self.assertEqual(pets[1].city, "Kirkland")
        self.assertEqual(pets[1].source_name, "PetSmart Charities Eastside (Kirkland, WA)")

    def test_inspect_detail_html_stale_vs_active(self) -> None:
        from src.providers.petsmart_charities import inspect_detail_html

        blank_adopted_html = """
        <h1><span>Hi, I'm</span>
          <span class="heading-1 block text-blue-700"></span>
        </h1>
        <dt>Currently Located At</dt>
        <dd><span class="body-base">,</span></dd>
        """
        self.assertEqual(inspect_detail_html(blank_adopted_html), (True, None))

        active_html = """
        <h1><span>Hi, I'm</span>
          <span class="heading-1 block text-blue-700">Freya</span>
        </h1>
        <dt>Currently Located At</dt>
        <dd><span class="body-base">Purrfectly Paired Cat Rescue,</span></dd>
        """
        self.assertEqual(
            inspect_detail_html(active_html), (False, "Purrfectly Paired Cat Rescue")
        )

        cookie_html = "<p>We couldn't load this pet. Please enable cookies.</p>"
        self.assertEqual(inspect_detail_html(cookie_html), (False, None))


class TestCrossSourceDedup(unittest.TestCase):
    def test_skips_same_name_and_city_from_direct_shelter(self) -> None:
        from main import filter_cross_source_duplicates

        with tempfile.TemporaryDirectory() as tmpdir:
            store = SeenPetsStore(Path(tmpdir) / "seen_pets.json")
            direct_kurama = Pet(
                source_id="seattle_humane",
                source_name="Seattle Humane",
                pet_id="62161167",
                name="Kurama",
                species="cat",
                sex="female",
                age_text="7 months old",
                age_months=7.0,
                breed="Domestic Shorthair mix",
                color="orange",
                url="https://www.seattlehumane.org/pet-detail?pet=62161167",
                city="Bellevue",
            )
            store.mark_seen(direct_kurama)

            agg_kurama_bellevue = Pet(
                source_id="petsmart_charities_eastside",
                source_name="PetSmart Charities Eastside (Bellevue, WA)",
                pet_id="50195338",
                name="Kurama",
                species="cat",
                sex="female",
                age_text="Kitten",
                age_months=4.0,
                breed="Domestic Shorthair",
                color="orange or red",
                url="https://petsmartcharities.org/adopt-a-pet/find-a-pet/results/50195338",
                city="Bellevue",
            )
            agg_kurama_woodinville = Pet(
                **{**agg_kurama_bellevue.__dict__, "pet_id": "99999999", "city": "Woodinville"}
            )
            agg_lynley = Pet(
                **{
                    **agg_kurama_bellevue.__dict__,
                    "pet_id": "46995182",
                    "name": "Lynley Lou",
                    "city": "Kirkland",
                }
            )

            kept, skipped = filter_cross_source_duplicates(
                pets=[agg_kurama_bellevue, agg_kurama_woodinville, agg_lynley],
                dedupe_sources={"seattle_humane"},
                direct_matches=[],
                store=store,
                shelter_cities={"seattle_humane": "Bellevue"},
            )
            self.assertEqual(skipped, 1)
            self.assertEqual([p.pet_id for p in kept], ["99999999", "46995182"])


if __name__ == "__main__":
    unittest.main()
