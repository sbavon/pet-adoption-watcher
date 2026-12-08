# Pet Adoption Watcher

Automated, zero-cost pet adoption monitor powered by **GitHub Actions** and pure Python 3 (no third-party dependencies).

Currently configured to monitor **Seattle Humane** (`PP1141`), **Seattle Animal Shelter** (`PP6177`), and **PetSmart Charities Eastside** (Bellevue, Woodinville, Kirkland, Redmond, Bothell, Issaquah, Sammamish, Mercer Island, Newcastle, Kenmore) for **all female cats under 1 year old**, with **orange / ginger / buff cats prioritized at the top** of every update, and designed with a modular provider + notifier architecture so you can easily add more shelters and adoption websites later.

---

## How It Works

1. Triggered on a schedule (via Google Apps Script / external cron calling `workflow_dispatch`, plus GitHub's fallback `schedule`), `.github/workflows/watch.yml` runs `python3 main.py`.
2. Each enabled shelter in `config.json` is fetched via its provider (`src/providers/`):
   - **Seattle Humane** via its real-time upstream **24Petconnect** feed (`PP1141`), linking directly to `https://www.seattlehumane.org/pet-detail?pet=<ID>`.
   - **Seattle Animal Shelter** via its real-time upstream **24Petconnect** feed (`PP6177`), linking directly to the pet's listing (plus Seattle.gov adoption info).
   - **PetSmart Charities Eastside** via `petsmartcharities.org` (`kitten` + `young`, tagging `Orange or Red` / `Orange or Red Tabby` first then scanning all other colors, filtered to Eastside WA cities, validated for active listings, and deduplicated against direct shelters), covering PetSmart Woodinville (Purrfectly Paired), PetSmart Bellevue Overlake partners, Homeward Pet, MEOW Cat Rescue, and nearby rescues.
3. Every candidate matching species, sex, and age is tagged for priority coat colors (`priority_color_keywords`) and checked against `data/seen_pets.json`.
4. If any **new** matching pets appear — **or a previously seen pet without a photo gets a photo uploaded** — the watcher:
   - Sorts **priority orange matches to the very top** (followed by other new matches and photo-added updates).
   - Opens **one combined GitHub Issue** (1 email per run) highlighting `🧡 PRIORITY` orange cats first, with photos, ages, coat colors, and direct shelter links.
   - Optionally sends one combined push notification via **ntfy.sh** (`urgent` priority for orange matches), **Discord**, or **Slack** if secrets are configured.
   - Commits `data/seen_pets.json` so you won't get duplicate alerts for the same pet or photo.

---

## Getting Email / Push Alerts

### 1. GitHub Issue Email Alerts (Works Automatically)
Make sure you are watching this repository so GitHub emails you when a new Issue is opened:
- Click **Watch** (top right of this repo) → **All Activity**.
- Check your email notification preferences at `https://github.com/settings/notifications`.

### 2. Optional: Instant Phone Push Notifications via `ntfy.sh` (Free, 30 Seconds)
1. Install the free **ntfy** app on iOS/Android (or use `https://ntfy.sh`).
2. Subscribe to a hard-to-guess topic name (e.g., `my-orange-cat-alerts-9f4k2`).
3. In this repo, go to **Settings → Secrets and variables → Actions → New repository secret**:
   - Name: `NTFY_TOPIC`
   - Value: your topic name

### 3. Optional: Discord or Slack
Add a Repository Secret named `DISCORD_WEBHOOK_URL` or `SLACK_WEBHOOK_URL`.

---

## Customizing Search Criteria (`config.json`)

Edit `config.json` directly in GitHub:

```json
"criteria": {
  "species": ["cat"],
  "sex": ["female"],
  "max_age_months": 12,
  "color_keywords": [],
  "exclude_color_keywords": [],
  "priority_color_keywords": ["orange", "ginger", "buff", "apricot", "marmalade"],
  "require_photo_for_non_priority": true
}
```

- **Currently matching all colors** (`"color_keywords": []`) while highlighting any coat matching `"priority_color_keywords"` at the top of every alert (`🧡 PRIORITY`).
- **Non-orange cats wait for a photo** (`"require_photo_for_non_priority": true`): non-orange kittens without a photo yet are skipped silently and alert once their photo is uploaded; priority orange kittens still alert immediately even before a photo is posted (with a `📸 Photo Added` follow-up once their photo arrives).
- **Want orange cats ONLY (hide non-orange cats)?**
  Copy the list into `"color_keywords"` and set `"include_all_colors": false` under `petsmart_charities_eastside`.
- **Want pure orange / orange tabby only (exclude calicos / orange-and-white)?**
  Set:
  ```json
  "exclude_color_keywords": ["white", "grey", "gray", "black", "brown", "calico", "tortie"]
  ```

---

## Expanding to Other Shelters & Sites

### Option A: Add Any Other 24Petconnect Shelter (No Code Needed)
Many shelters use 24Petconnect (PetPoint/Petango). Just add another object under `"shelters"` in `config.json`:

```json
{
  "id": "another_shelter",
  "name": "Another Local Shelter",
  "provider": "24petconnect",
  "enabled": true,
  "config": {
    "shelter_code": "SHELTER_CODE_HERE",
    "animal_types": ["CAT"],
    "shelter_info": "Optional address / hours shown in alerts"
  }
}
```

### Option B: Add a Completely Different Website / Platform
1. Create a new provider in `src/providers/<site_name>.py` subclassing `ShelterProvider` (`src/providers/base.py`) and returning normalized `Pet` objects (`src/models.py`).
2. Register your provider in `PROVIDER_REGISTRY` inside `src/providers/__init__.py`.
3. Add the shelter entry to `config.json` with `"provider": "<site_name>"`.

All filtering (`src/filters.py`), deduplication (`data/seen_pets.json`), and alert channels (`src/notifiers/`) work automatically for every new provider!

---

## Local Testing

```bash
# Run unit tests
python3 -m unittest discover -s tests -v

# Dry-run against live shelters without sending alerts or modifying state
python3 main.py --dry-run
```

---

## Good to Know

- **GitHub 60-day inactivity rule:** GitHub automatically pauses scheduled workflows in repositories with no commits for 60 days. Whenever a new match updates `data/seen_pets.json`, the timer resets; otherwise you can re-enable the workflow under the **Actions** tab with one click.
- **Seattle Humane adoption tip:** Adoptions are walk-in, first-come first-served (Tuesday–Sunday, 12pm–6pm at 13212 SE Eastgate Way, Bellevue, WA).
