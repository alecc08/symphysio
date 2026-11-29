"""Seeding a new account, plus the suggestion pool for the Settings typeahead.

The actual preset sets live in `app/profiles.py`: an account picks one at sign-up
(or `none` to start empty) and `seed_catalog` writes it out as ordinary definition
rows. The postnatal set is still the one the module re-exports as `EXERCISES` /
`SYMPTOMS` / `CONTEXTS`, because that set is also what the suggestion pool is
built around — the app's primary use is the postnatal window.

Nothing here is prescriptive or medical advice — every preset can be renamed,
reordered or removed in Settings, and new ones can be typed in.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from .db import Database
from .i18n import DEFAULT_LOCALE
from .ids import new_id
from .presets_fr import name_for
from .profiles import DEFAULT_PROFILE, POSTNATAL_PELVIC, PROFILES

# Re-exported from the postnatal profile so the rest of this module (and the
# suggestion pool) can talk about "the usual set" without repeating it.
EXERCISES = POSTNATAL_PELVIC.exercises
SYMPTOMS = POSTNATAL_PELVIC.symptoms
CONTEXTS = POSTNATAL_PELVIC.contexts

# Suggestion pool: offered in Settings -> "Suggested presets", never auto-added.
# exercises: name, body_region, sets, reps, sec;  symptoms: name, region;
# contexts: (category, name)
SUGGESTED_EXERCISES: tuple[tuple[str, str, int | None, int | None, int | None], ...] = (
    ("Ankle Pumps", "ankles", 2, 15, None),
    ("Hip Flexor Stretch", "hip_flexors", 2, None, 30),
    ("Piriformis Stretch", "hips", 2, None, 30),
    ("Supine Marching", "core", 2, 10, None),
    ("Dead Bug (Modified)", "core", 2, 8, None),
    ("Bridge Marching", "hips", 2, 10, None),
    ("Side Plank (Knees)", "obliques", 2, None, 20),
    ("Suitcase Carry (Light)", "obliques", 2, None, 40),
    ("Half-Kneeling Chop", "core", 2, 8, None),
    ("Deep Squat Hold", "pelvic_floor", 2, None, 30),
    ("Calf Raise", "ankles", 3, 15, None),
    ("Shoulder Rolls", "upper_back", 2, 10, None),
    ("Nursing Posture Stretch", "neck", 2, None, 30),
    ("Stair Step-Ups", "hips", 2, 10, None),
)

# symptoms: name, region, usual episode length in minutes — the same shape as a
# profile's rows, so a one-tap suggestion carries the same honest default.
SUGGESTED_SYMPTOMS: tuple[tuple[str, str, int], ...] = (
    ("Postpartum Bleeding", "lower_belly", 480),
    ("Pressure / Bulge", "pelvic_floor", 240),
    ("Incomplete Bladder Emptying", "bladder", 60),
    ("Constipation", "bowel", 720),
    ("Hemorrhoid Pain", "bowel", 360),
    ("Numbness / Tingling", "perineum", 60),
    ("Neck & Shoulder Pain", "neck", 240),
    ("Wrist & Thumb Pain", "wrist", 240),
    ("Knee Pain", "knee", 360),
    ("Headache", "head", 300),
    ("Fatigue", "whole_body", 720),
    ("Breastfeeding Discomfort", "chest", 120),
    ("Swelling", "legs", 480),
    ("Hip Pinching", "hips", 180),
)

SUGGESTED_CONTEXTS: tuple[tuple[str, str], ...] = (
    ("relief", "Paracetamol"),
    ("relief", "Warm Shower"),
    ("relief", "Support Wear"),
    ("relief", "Nursing Pillow"),
    ("relief", "Fibre"),
    ("relief", "Hydration"),
    ("relief", "Massage"),
    ("relief", "Perineal Spray"),
    ("trigger", "Car Seat Lifting"),
    ("trigger", "Climbing Stairs"),
    ("trigger", "Long Driving"),
    ("trigger", "Feeding Posture"),
    ("trigger", "Return to Exercise Too Soon"),
    ("trigger", "Twin / Multiples Load"),
)


async def seed_catalog(
    db: Database,
    user_id: str,
    profile_key: str = DEFAULT_PROFILE,
    locale: str = DEFAULT_LOCALE,
) -> int:
    """Write the chosen profile's presets as ordinary definition rows.

    Returns how many rows were created, which is 0 for `none` — a valid choice,
    not an error. Every row records the profile that seeded it, so Settings can
    later say "restore my set" without guessing.

    `locale` decides the *spelling written into the rows*, because a name is data
    once it exists: the person can rename it, the diary quotes it, and the CSV a
    physiotherapist opens prints it. A French account is therefore seeded in
    French, and a later language switch deliberately leaves those rows alone —
    re-translating someone's history would be the worst kind of quiet edit.
    """
    profile = PROFILES.get(profile_key) or PROFILES[DEFAULT_PROFILE]
    localized = partial(name_for, locale=locale)
    await db.executemany(
        "INSERT INTO exercise_definitions"
        " (id, user_id, name, body_region, default_sets, default_reps, default_sec, sort_order,"
        "  profile_key)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (new_id(), user_id, localized(text), region, sets, reps, sec, index, profile.key)
            for index, (text, region, sets, reps, sec) in enumerate(profile.exercises)
        ],
    )
    await db.executemany(
        "INSERT INTO symptom_definitions (id, user_id, name, default_region,"
        " default_duration_min, sort_order, profile_key)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (new_id(), user_id, localized(text), region, duration, index, profile.key)
            for index, (text, region, duration) in enumerate(profile.symptoms)
        ],
    )
    await db.executemany(
        "INSERT INTO context_definitions (id, user_id, category, name, sort_order, profile_key)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [
            (new_id(), user_id, category, localized(text), index, profile.key)
            for index, (category, text) in enumerate(profile.contexts)
        ],
    )
    return len(profile.exercises) + len(profile.symptoms) + len(profile.contexts)


def suggestions(
    kind: str, existing_names: set[str], locale: str = DEFAULT_LOCALE
) -> list[dict[str, Any]]:
    """Preset ideas the user does not already have (case-insensitive match).

    Each row is shaped exactly like that kind's create model, so the client can
    POST it back unchanged — the models are `extra="forbid"`, so mixing fields
    between kinds would be rejected.

    The names are offered in the account's language, which is also what makes the
    filter work for a French account: its existing rows are French, so a French
    suggestion it already has is dropped by the same casefold comparison.
    """
    taken = {name.casefold() for name in existing_names}
    if kind == "exercises":
        return [
            {
                "name": name_for(name, locale),
                "body_region": region,
                "default_sets": sets,
                "default_reps": reps,
                "default_sec": sec,
            }
            for name, region, sets, reps, sec in SUGGESTED_EXERCISES
            if name.casefold() not in taken and name_for(name, locale).casefold() not in taken
        ]
    if kind == "symptoms":
        return [
            {
                "name": name_for(name, locale),
                "default_region": region,
                "default_duration_min": duration,
            }
            for name, region, duration in SUGGESTED_SYMPTOMS
            if name.casefold() not in taken and name_for(name, locale).casefold() not in taken
        ]
    return [
        {"name": name_for(name, locale), "category": category}
        for category, name in SUGGESTED_CONTEXTS
        if name.casefold() not in taken and name_for(name, locale).casefold() not in taken
    ]
