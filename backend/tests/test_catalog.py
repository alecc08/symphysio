"""Catalog CRUD: seeding, archiving instead of deleting, ordering, conflicts."""

from __future__ import annotations

from fastapi.testclient import TestClient

from .conftest import catalog_ids, csrf_headers, register


def _h(client: TestClient) -> dict[str, str]:
    return csrf_headers(client)


def test_defaults_are_seeded_per_kind(client: TestClient) -> None:
    register(client)
    assert len(catalog_ids(client, "exercises")) == 10
    assert len(catalog_ids(client, "symptoms")) == 10
    contexts = catalog_ids(client, "contexts")
    assert len(contexts) == 16
    assert {item["category"] for item in contexts} == {"relief", "trigger"}
    relief = client.get("/api/v1/catalog/contexts", params={"category": "relief"}).json()
    assert len(relief) == 8
    assert all(item["is_archived"] is False for item in relief)


def test_create_update_and_archive(client: TestClient) -> None:
    register(client)
    created = client.post(
        "/api/v1/catalog/exercises",
        json={"name": "Deep Neck Flexion", "body_region": "neck", "default_reps": 8},
        headers=_h(client),
    )
    assert created.status_code == 201
    definition_id = created.json()["id"]
    assert created.json()["sort_order"] == 10

    patched = client.patch(
        f"/api/v1/catalog/exercises/{definition_id}",
        json={"default_reps": 12, "body_region": "upper_back"},
        headers=_h(client),
    )
    assert patched.status_code == 200
    assert patched.json()["default_reps"] == 12
    assert patched.json()["body_region"] == "upper_back"

    archived = client.patch(
        f"/api/v1/catalog/exercises/{definition_id}",
        json={"is_archived": True},
        headers=_h(client),
    )
    assert archived.status_code == 200 and archived.json()["is_archived"] is True
    visible = client.get("/api/v1/catalog/exercises").json()
    assert definition_id not in {item["id"] for item in visible}
    with_archived = client.get(
        "/api/v1/catalog/exercises", params={"include_archived": True}
    ).json()
    assert definition_id in {item["id"] for item in with_archived}


def test_duplicate_names_conflict_case_insensitively(client: TestClient) -> None:
    register(client)
    first = client.post("/api/v1/catalog/symptoms", json={"name": "Zap Pain"}, headers=_h(client))
    assert first.status_code == 201
    second = client.post("/api/v1/catalog/symptoms", json={"name": "zap pain"}, headers=_h(client))
    assert second.status_code == 409


def test_cannot_touch_another_users_catalog(client: TestClient) -> None:
    register(client)
    definition_id = catalog_ids(client)[0]["id"]
    client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    register(client, email="other@example.com")
    other_ids = {item["id"] for item in catalog_ids(client)}
    assert definition_id not in other_ids
    stolen = client.patch(
        f"/api/v1/catalog/exercises/{definition_id}",
        json={"name": "Hijacked"},
        headers=_h(client),
    )
    assert stolen.status_code == 404


def test_reorder_persists(client: TestClient) -> None:
    register(client)
    items = catalog_ids(client, "symptoms")
    order = [item["id"] for item in items][::-1]
    result = client.post(
        "/api/v1/catalog/symptoms/reorder", json={"ids": order}, headers=_h(client)
    )
    assert result.status_code == 200
    assert result.json()["updated"] == len(order)
    assert [item["id"] for item in catalog_ids(client, "symptoms")] == order


def test_suggestions_exclude_what_you_already_have(client: TestClient) -> None:
    register(client)
    suggestions = client.get("/api/v1/catalog/symptoms/suggestions").json()
    seeded = {item["name"] for item in catalog_ids(client, "symptoms")}
    names = {item["name"] for item in suggestions}
    assert "Postpartum Bleeding" in names
    assert not (seeded & names), "suggestions must not repeat existing presets"

    created = client.post(
        "/api/v1/catalog/symptoms",
        json={"name": "Postpartum Bleeding", "default_region": "lower_belly"},
        headers=_h(client),
    )
    assert created.status_code == 201
    after = {item["name"] for item in client.get("/api/v1/catalog/symptoms/suggestions").json()}
    assert "Postpartum Bleeding" not in after


def test_suggestions_for_each_kind(client: TestClient) -> None:
    register(client)
    exercises = client.get("/api/v1/catalog/exercises/suggestions").json()
    contexts = client.get("/api/v1/catalog/contexts/suggestions").json()
    assert exercises and all("default_sets" in item for item in exercises)
    assert {"relief", "trigger"} <= {item["category"] for item in contexts}
    assert client.get("/api/v1/catalog/unknown/suggestions").status_code == 404


def test_suggestions_post_back_unchanged(client: TestClient) -> None:
    """The suggestion payload is a create payload: models are extra='forbid'."""
    register(client)
    for kind in ("exercises", "symptoms", "contexts"):
        suggestion = client.get(f"/api/v1/catalog/{kind}/suggestions").json()[0]
        created = client.post(f"/api/v1/catalog/{kind}", json=suggestion, headers=_h(client))
        assert created.status_code == 201, (kind, created.text)


# -- the one-tap bar --------------------------------------------------------


def _put_bar(client: TestClient, *items: dict) -> tuple[int, dict]:
    response = client.put(
        "/api/v1/catalog/quick-add", json={"items": list(items)}, headers=_h(client)
    )
    return response.status_code, response.json()


def test_the_bar_is_empty_until_you_build_it(client: TestClient) -> None:
    """One horizontal strip, any mix of kinds, position is the order you saved."""
    register(client)
    assert client.get("/api/v1/catalog/quick-add").json() == []

    exercise = catalog_ids(client, "exercises")[0]
    symptom = catalog_ids(client, "symptoms")[0]
    context = catalog_ids(client, "contexts")[0]
    code, body = _put_bar(
        client,
        {
            "event_type": "symptom",
            "definition_id": symptom["id"],
            "severity": 4,
            "duration_min": 90,
        },
        {"event_type": "exercise", "definition_id": exercise["id"]},
        {"event_type": "context", "definition_id": context["id"]},
    )
    assert code == 200
    items = body["items"]
    assert [item["position"] for item in items] == [0, 1, 2]
    assert [item["definition_name"] for item in items] == [
        symptom["name"],
        exercise["name"],
        context["name"],
    ]
    assert items[0]["severity"] == 4 and items[0]["duration_min"] == 90
    assert items[1]["severity"] is None and items[1]["definition_archived"] is False
    assert client.get("/api/v1/catalog/quick-add").json() == items

    # Replace, not append: an add, a remove and a reorder are all one PUT.
    code, body = _put_bar(client, {"event_type": "context", "definition_id": context["id"]})
    assert code == 200
    assert [(item["event_type"], item["position"]) for item in body["items"]] == [("context", 0)]


def test_only_a_symptom_button_may_carry_a_number(client: TestClient) -> None:
    """A severity on an exercise button is a number no screen could explain."""
    register(client)
    exercise = catalog_ids(client, "exercises")[0]
    context = catalog_ids(client, "contexts")[0]
    for bad in (
        {"event_type": "exercise", "definition_id": exercise["id"], "severity": 7},
        {"event_type": "context", "definition_id": context["id"], "duration_min": 30},
        {"event_type": "symptom", "definition_id": exercise["id"], "severity": 0},
        {"event_type": "symptom", "definition_id": exercise["id"], "duration_min": -1},
    ):
        assert _put_bar(client, bad)[0] == 422, bad
    assert client.get("/api/v1/catalog/quick-add").json() == []

    symptom = catalog_ids(client, "symptoms")[0]
    assert _put_bar(
        client,
        {"event_type": "symptom", "definition_id": symptom["id"], "severity": 1, "duration_min": 0},
    )[0] == 200


def test_the_bar_refuses_dead_buttons_and_bad_shapes(client: TestClient) -> None:
    """Every button is checked before anything is written.

    A half-saved bar is the worst outcome here: the person taps a button that
    logs nothing, and the Settings sheet looks like it worked.
    """
    register(client)
    symptom = catalog_ids(client, "symptoms")[0]
    assert _put_bar(client, {"event_type": "symptom", "definition_id": symptom["id"]})[0] == 200

    assert _put_bar(client, {"event_type": "symptom", "definition_id": "nope"})[0] == 404
    assert _put_bar(client, {"event_type": "unknown", "definition_id": symptom["id"]})[0] == 422
    assert _put_bar(
        client,
        {"event_type": "symptom", "definition_id": symptom["id"]},
        {"event_type": "symptom", "definition_id": symptom["id"]},
    )[0] == 422
    presets = catalog_ids(client, "exercises") + catalog_ids(client, "symptoms")
    too_many = [{"event_type": "exercise", "definition_id": item["id"]} for item in presets]
    assert len(too_many) > 12, "the bar is capped, and the cap belongs in a strip"
    assert _put_bar(client, *too_many)[0] == 422

    # Every call above failed, so the one good bar is still the saved one.
    kept = client.get("/api/v1/catalog/quick-add").json()
    assert [item["definition_id"] for item in kept] == [symptom["id"]]


def test_a_button_outlives_its_preset_being_archived(client: TestClient) -> None:
    """Un-archiving brings the button back, so the bar must not have eaten it.

    What the editor gets instead is the flag that explains why that button is
    inert, and a refusal to save a bar that still offers it.
    """
    register(client)
    symptom = catalog_ids(client, "symptoms")[0]
    symptom_id = symptom["id"]
    assert _put_bar(
        client, {"event_type": "symptom", "definition_id": symptom_id, "severity": 5}
    )[0] == 200
    client.patch(
        f"/api/v1/catalog/symptoms/{symptom_id}",
        json={"is_archived": True},
        headers=_h(client),
    )

    items = client.get("/api/v1/catalog/quick-add").json()
    assert len(items) == 1 and items[0]["definition_archived"] is True
    assert items[0]["definition_name"] == symptom["name"]
    assert _put_bar(client, {"event_type": "symptom", "definition_id": symptom_id})[0] == 409


def test_the_bar_is_yours_alone(client: TestClient) -> None:
    """Another account's preset is not a button, even by id guesswork."""
    register(client)
    symptom = catalog_ids(client, "symptoms")[0]
    assert _put_bar(client, {"event_type": "symptom", "definition_id": symptom["id"]})[0] == 200

    client.post("/api/v1/auth/logout", headers=_h(client))
    register(client, email="someone.else@example.com")
    assert client.get("/api/v1/catalog/quick-add").json() == []
    assert _put_bar(client, {"event_type": "symptom", "definition_id": symptom["id"]})[0] == 404
