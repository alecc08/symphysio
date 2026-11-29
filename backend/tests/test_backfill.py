"""Migration 005 run against a real 004-era database.

A symptom log became an interval, which means every row written before that
decision had a hole where the length should be. The product owner asked for the
hole to be filled with the 4-hour default rather than left empty — the one place
this project bends its no-guessed-numbers rule — so the whole point of this file
is to check the bend stayed honest:

* the old rows really do get a length, so charts and "still hurting" work on a
  diary that predates the change;
* they are stamped as assumed, so nothing may print those hours as measured;
* a row that already had a chosen length is left exactly as it was;
* and no preset is quietly given an opinion it never had.

The database is built from the migration files themselves, not from the current
models, which is what makes the test about the migration rather than about the
app's happy path.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from .conftest import EMAIL, MIGRATIONS, PASSWORD, configure, csrf_headers

#: Everything that existed before 005, in the order `Database.migrate` applies it.
LEGACY = (
    "001_init.sql",
    "002_email_verification.sql",
    "003_profiles_and_plan.sql",
    "004_preferences.sql",
)

NOW = int(time.time())
MONTH_AGO = NOW - 30 * 86_400
OLD_LOG = MONTH_AGO
CHOSEN_LOG = MONTH_AGO + 6 * 3_600


def _build_legacy_database(path: Path) -> None:
    """A 004-era account: one preset, two symptom rows, neither with a duration."""
    from app.security import hash_password

    conn = sqlite3.connect(path)
    try:
        for name in LEGACY:
            conn.executescript((MIGRATIONS / name).read_text(encoding="utf-8"))
        # `schema_migrations` is created by the app, so a hand-built database has
        # to record what it has already applied or the app would re-run them.
        conn.execute(
            "CREATE TABLE schema_migrations ("
            " name TEXT PRIMARY KEY, applied_at_utc INTEGER NOT NULL)"
        )
        conn.executemany(
            "INSERT INTO schema_migrations (name, applied_at_utc) VALUES (?, ?)",
            [(name, MONTH_AGO) for name in LEGACY],
        )
        conn.execute(
            "INSERT INTO users (id, email, password_hash, created_at_utc) VALUES (?, ?, ?, ?)",
            ("legacy-user", EMAIL, hash_password(PASSWORD), MONTH_AGO),
        )
        conn.execute(
            "INSERT INTO symptom_definitions (id, user_id, name, default_region)"
            " VALUES (?, ?, ?, ?)",
            ("legacy-symptom", "legacy-user", "Heaviness / Dragging", "pelvic_floor"),
        )
        conn.executemany(
            "INSERT INTO symptom_logs (id, user_id, symptom_id, body_region, occurred_at_utc,"
            " logged_at_utc, tz_offset_min, severity, duration_min, note)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                # The common old case: nobody was ever asked how long.
                ("log-assumed", "legacy-user", "legacy-symptom", "pelvic_floor", OLD_LOG,
                 OLD_LOG, 0, 6, None, None),
                # A row that did have a length keeps it, and keeps being measured.
                ("log-chosen", "legacy-user", "legacy-symptom", "pelvic_floor", CHOSEN_LOG,
                 CHOSEN_LOG, 0, 3, 25, None),
            ],
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def migrated_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """The app starting up on that database, which is what runs 005."""
    configure(tmp_path, monkeypatch)
    _build_legacy_database(tmp_path / "test.sqlite")
    from app.main import create_app

    with TestClient(create_app()) as client:
        yield client


def _items(client: TestClient) -> list[dict]:
    response = client.get("/api/v1/timeline")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_login_still_works_after_the_migration(migrated_client: TestClient) -> None:
    """The old password hash and the new schema, i.e. the migration broke nothing."""
    login = migrated_client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert login.status_code == 200, login.text


def test_old_rows_gain_an_assumed_four_hours(migrated_client: TestClient) -> None:
    login = migrated_client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert login.status_code == 200, login.text

    by_id = {item["id"]: item for item in _items(migrated_client)}
    assumed = by_id["log-assumed"]
    assert assumed["duration_min"] == 240
    assert assumed["duration_default"] == 1, "the backfill has to be identifiable"

    chosen = by_id["log-chosen"]
    assert chosen["duration_min"] == 25 and chosen["duration_default"] == 0


def test_an_old_row_behaves_like_an_episode(migrated_client: TestClient) -> None:
    """The point of the backfill: a diary that predates episodes still has them.

    The row from a month ago is a span now, so the "still hurting" list can answer
    for it — and says the length was assumed, not measured.
    """
    migrated_client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    active = migrated_client.get(
        "/api/v1/logs/symptoms/active", params={"at": OLD_LOG + 3_600}
    ).json()
    assert len(active) == 1
    flare = active[0]
    assert flare["symptom_id"] == "legacy-symptom"
    assert flare["started_at_utc"] == OLD_LOG
    assert flare["ends_at_utc"] == OLD_LOG + 240 * 60
    assert flare["logs"] == 1 and flare["duration_assumed"] is True

    # One hour into the *measured* 25-minute row there is nothing running: the
    # backfill did not stretch the row that had a real answer.
    assert migrated_client.get(
        "/api/v1/logs/symptoms/active", params={"at": CHOSEN_LOG + 60 * 60}
    ).json() == []


def test_no_preset_is_given_an_opinion_it_never_had(migrated_client: TestClient) -> None:
    """`default_duration_min` stays NULL on a pre-existing preset.

    Seeding every old preset with 240 would make the fallback look like a choice
    somebody made per symptom, and Settings would show a number nobody typed.
    """
    migrated_client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    presets = migrated_client.get(
        "/api/v1/catalog/symptoms", params={"include_archived": True}
    ).json()
    assert [item["default_duration_min"] for item in presets] == [None]

    # Which means a new log on that old preset falls through to 240 — flagged.
    created = migrated_client.post(
        "/api/v1/logs/symptoms",
        json={"symptom_id": "legacy-symptom", "severity": 4, "occurred_at_utc": NOW},
        headers=csrf_headers(migrated_client),
    )
    assert created.status_code == 201, created.text
    assert created.json()["episode"]["duration_min"] == 240
    assert created.json()["episode"]["duration_assumed"] is True
