"""Quick logging, retroactive timestamps, the unified timeline and Undo.

The symptom half of that is duration-aware now: a log carries how long the
symptom was running, and every test below checks *who* supplied that number —
the person, the preset, or the app's 4-hour fallback — because the UI has to be
able to say which of the three it is printing.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient

from .conftest import catalog_ids, csrf_headers, register

NOW = int(time.time())


def _h(client: TestClient) -> dict[str, str]:
    return csrf_headers(client)


def _first(client: TestClient, kind: str) -> dict[str, Any]:
    return catalog_ids(client, kind)[0]


def test_exercise_log_uses_definition_defaults(client: TestClient) -> None:
    register(client)
    exercise = _first(client, "exercises")  # Pelvic Floor Lifts: 3 sets x 10 reps
    response = client.post(
        "/api/v1/logs/exercises",
        json={"exercise_id": exercise["id"], "tz_offset_min": -300},
        headers=_h(client),
    )
    assert response.status_code == 201
    created = response.json()
    assert created["event_type"] == "exercise"
    item = client.get("/api/v1/timeline").json()["items"][0]
    assert item["definition_name"] == exercise["name"]
    assert item["sets_done"] == 3 and item["reps_done"] == 10
    assert item["tz_offset_min"] == -300
    assert abs(item["occurred_at_utc"] - NOW) < 120


def test_symptom_log_requires_severity_1_to_10(client: TestClient) -> None:
    register(client)
    symptom = _first(client, "symptoms")
    missing = client.post(
        "/api/v1/logs/symptoms", json={"symptom_id": symptom["id"]}, headers=_h(client)
    )
    assert missing.status_code == 422
    for bad in (0, 11):
        response = client.post(
            "/api/v1/logs/symptoms",
            json={"symptom_id": symptom["id"], "severity": bad},
            headers=_h(client),
        )
        assert response.status_code == 422
    ok = client.post(
        "/api/v1/logs/symptoms",
        json={"symptom_id": symptom["id"], "severity": 7, "body_region": "neck"},
        headers=_h(client),
    )
    assert ok.status_code == 201


def test_retroactive_timestamps_are_honoured(client: TestClient) -> None:
    register(client)
    context = catalog_ids(client, "contexts")[0]
    three_hours_ago = NOW - 3 * 3600
    created = client.post(
        "/api/v1/logs/contexts",
        json={"context_id": context["id"], "occurred_at_utc": three_hours_ago},
        headers=_h(client),
    )
    assert created.status_code == 201
    items = client.get("/api/v1/timeline").json()["items"]
    assert items[0]["occurred_at_utc"] == three_hours_ago
    assert items[0]["category"] == "relief"


def test_future_timestamps_are_clamped_to_now(client: TestClient) -> None:
    register(client)
    symptom = _first(client, "symptoms")
    started = int(time.time())
    client.post(
        "/api/v1/logs/symptoms",
        json={"symptom_id": symptom["id"], "severity": 3, "occurred_at_utc": started + 7_200},
        headers=_h(client),
    )
    item = client.get("/api/v1/timeline").json()["items"][0]
    # Clamped to the server clock, not to a constant captured at import time.
    assert started <= item["occurred_at_utc"] <= int(time.time())


def test_timeline_filters_and_paging(client: TestClient) -> None:
    register(client)
    exercise = _first(client, "exercises")
    for hours in (0, 2, 4, 26):
        client.post(
            "/api/v1/logs/exercises",
            json={"exercise_id": exercise["id"], "occurred_at_utc": NOW - hours * 3600},
            headers=_h(client),
        )
    page = client.get("/api/v1/timeline", params={"limit": 3}).json()
    assert len(page["items"]) == 3
    assert page["next_before"] is not None
    rest = client.get(
        "/api/v1/timeline", params={"limit": 3, "before": page["next_before"]}
    ).json()
    assert len(rest["items"]) == 1
    assert rest["next_before"] is None
    yesterday = client.get(
        "/api/v1/timeline", params={"from": NOW - 2 * 86_400, "to": NOW - 25 * 3600}
    ).json()
    assert len(yesterday["items"]) == 1
    only_symptoms = client.get("/api/v1/timeline", params={"event_type": "symptom"}).json()
    assert only_symptoms["items"] == []


def test_undo_deletes_and_second_delete_is_404(client: TestClient) -> None:
    register(client)
    symptom = _first(client, "symptoms")
    created = client.post(
        "/api/v1/logs/symptoms",
        json={"symptom_id": symptom["id"], "severity": 5},
        headers=_h(client),
    ).json()
    log_id = created["id"]
    deleted = client.delete(f"/api/v1/logs/symptom/{log_id}", headers=_h(client))
    assert deleted.status_code == 204
    assert client.get("/api/v1/timeline").json()["items"] == []
    assert client.delete(f"/api/v1/logs/symptom/{log_id}", headers=_h(client)).status_code == 404


def test_edit_a_log_entry(client: TestClient) -> None:
    register(client)
    symptom = _first(client, "symptoms")
    log_id = client.post(
        "/api/v1/logs/symptoms",
        json={"symptom_id": symptom["id"], "severity": 2, "note": "mild"},
        headers=_h(client),
    ).json()["id"]
    patched = client.patch(
        f"/api/v1/logs/symptom/{log_id}",
        json={"severity": 9, "note": "worse after walk"},
        headers=_h(client),
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["severity"] == 9 and body["note"] == "worse after walk"
    assert client.get("/api/v1/timeline").json()["items"][0]["primary_metric"] == 9


def test_logging_against_unknown_or_archived_definition(client: TestClient) -> None:
    register(client)
    symptom = _first(client, "symptoms")
    unknown = client.post(
        "/api/v1/logs/symptoms", json={"symptom_id": "nope", "severity": 5}, headers=_h(client)
    )
    assert unknown.status_code == 404
    client.patch(
        f"/api/v1/catalog/symptoms/{symptom['id']}",
        json={"is_archived": True},
        headers=_h(client),
    )
    archived = client.post(
        "/api/v1/logs/symptoms",
        json={"symptom_id": symptom["id"], "severity": 5},
        headers=_h(client),
    )
    assert archived.status_code == 409


# -- symptom episodes: the length, and who supplied it ----------------------


def _log(client: TestClient, **body: object) -> dict[str, Any]:
    response = client.post("/api/v1/logs/symptoms", json=body, headers=_h(client))
    assert response.status_code == 201, response.text
    return response.json()


def test_a_symptom_log_gets_the_presets_length(client: TestClient) -> None:
    """A symptom log is an interval now, and a blank length is not left blank.

    The three sources of the number have to stay distinguishable: the preset's
    usual length and the product's 4 h fallback are both *assumptions*, and the
    row says so; a typed number is an answer.
    """
    register(client)
    heaviness = _first(client, "symptoms")
    assert heaviness["default_duration_min"] == 240  # seeded per preset

    assumed = _log(client, symptom_id=heaviness["id"], severity=6, occurred_at_utc=NOW)
    assert assumed["episode"]["duration_min"] == 240
    assert assumed["episode"]["duration_assumed"] is True
    item = client.get("/api/v1/timeline").json()["items"][0]
    assert item["duration_min"] == 240 and item["duration_default"] == 1

    short = client.post(
        "/api/v1/catalog/symptoms",
        json={"name": "Night Leak", "default_region": "bladder", "default_duration_min": 10},
        headers=_h(client),
    ).json()
    assert short["default_duration_min"] == 10
    quick = _log(client, symptom_id=short["id"], severity=3, occurred_at_utc=NOW)
    assert quick["episode"]["duration_min"] == 10
    assert quick["episode"]["duration_assumed"] is True

    answered = _log(
        client,
        symptom_id=heaviness["id"],
        severity=6,
        duration_min=90,
        occurred_at_utc=NOW - 12 * 3_600,
    )
    assert answered["episode"]["duration_min"] == 90
    assert answered["episode"]["duration_assumed"] is False
    row = next(
        entry
        for entry in client.get("/api/v1/timeline").json()["items"]
        if entry["id"] == answered["id"]
    )
    assert row["duration_min"] == 90 and row["duration_default"] == 0


def test_tapping_a_running_flare_extends_it(client: TestClient) -> None:
    """"Still hurting" is one flare with two logs, not two flares.

    The write answers with the episode it just made, because that is the only way
    the toast can say *until 20:00* instead of *logged*.
    """
    register(client)
    symptom = _first(client, "symptoms")
    start = NOW - 12 * 3_600
    first = _log(
        client, symptom_id=symptom["id"], severity=5, duration_min=240, occurred_at_utc=start
    )
    assert first["episode"]["continuing"] is False

    again = _log(
        client,
        symptom_id=symptom["id"],
        severity=6,
        duration_min=240,
        occurred_at_utc=start + 5_400,
    )
    episode = again["episode"]
    assert episode["continuing"] is True
    assert episode["logs"] == 2 and episode["continued_logs"] == 1
    assert episode["started_at_utc"] == start
    assert episode["duration_min"] == 330  # 12:00 through 17:30, one span

    later = _log(
        client,
        symptom_id=symptom["id"],
        severity=4,
        duration_min=240,
        occurred_at_utc=start + 8 * 3_600,
    )
    assert later["episode"]["continuing"] is False
    assert later["episode"]["logs"] == 1


def test_the_active_list_reports_the_flare_still_running(client: TestClient) -> None:
    """The "still hurting" state, and the minute it stops being true."""
    register(client)
    symptom = _first(client, "symptoms")
    logged = _log(client, symptom_id=symptom["id"], severity=5)
    created = client.get("/api/v1/timeline").json()["items"][0]
    assert created["id"] == logged["id"]

    active = client.get("/api/v1/logs/symptoms/active").json()
    assert len(active) == 1
    flare = active[0]
    assert flare["symptom_id"] == symptom["id"] and flare["name"] == symptom["name"]
    assert flare["logs"] == 1 and flare["duration_assumed"] is True
    assert 230 <= flare["minutes_left"] <= 240

    # The expiry minute is not "still hurting", and an archived preset stops
    # being announced even while its span is open.
    assert client.get(
        "/api/v1/logs/symptoms/active", params={"at": flare["ends_at_utc"]}
    ).json() == []
    client.patch(
        f"/api/v1/catalog/symptoms/{symptom['id']}",
        json={"is_archived": True},
        headers=_h(client),
    )
    assert client.get("/api/v1/logs/symptoms/active").json() == []


def test_an_edit_makes_an_assumed_length_measured(client: TestClient) -> None:
    """A PATCH is an answer, so the flag clears for the field that was edited.

    Editing one number must not launder the other: fixing the length leaves a
    severity nobody chose still marked as the drawer's default.
    """
    register(client)
    symptom = _first(client, "symptoms")
    log_id = _log(
        client,
        symptom_id=symptom["id"],
        severity=5,
        severity_default=True,
        occurred_at_utc=NOW,
    )["id"]
    patched = client.patch(
        f"/api/v1/logs/symptom/{log_id}", json={"duration_min": 45}, headers=_h(client)
    ).json()
    assert patched["duration_min"] == 45 and patched["duration_default"] == 0
    assert patched["severity_default"] == 1

    length = client.patch(
        f"/api/v1/logs/symptom/{log_id}",
        json={"severity": 8},
        headers=_h(client),
    ).json()
    assert length["severity_default"] == 0 and length["duration_default"] == 0
