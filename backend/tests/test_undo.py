"""A14: undo the last chat change. Gemini and Google are faked; undo itself must call neither."""

from copy import deepcopy

import pytest
from conftest import VALID_USER, register
from sqlalchemy import select
from test_geocoding import ART, JAZZ, coordinates, fake_google, found
from test_lodging import add_lodging_rows
from test_plan import FIRST_PLAN, SECOND_PLAN, activity, add_user_line, create_trip, use_fake_gemini

from app.database import get_db
from app.main import app
from app.models import TripLodging
from app.services import geocoding, llm

# Two chat changes, each renaming one activity (dates and categories stay the same).
FIRST_CHANGE = deepcopy(FIRST_PLAN)
FIRST_CHANGE["days"][1]["activities"][1].update(
    name="Free evening walk", location="Free evening walk address", estimated_cost=0
)
FIRST_CHANGE["total_estimated_cost"] = 57.0

SECOND_CHANGE = deepcopy(FIRST_CHANGE)
SECOND_CHANGE["days"][0]["activities"][1].update(
    name="Food market lunch", location="Food market lunch address", estimated_cost=15
)
SECOND_CHANGE["total_estimated_cost"] = 47.0

NOTHING_TO_UNDO = "Nothing to undo."


def plan_url(trip_id: int) -> str:
    return f"/api/trips/{trip_id}/plan"


def refine(client, trip_id: int, message: str = "Make day two cheaper."):
    return client.post(f"{plan_url(trip_id)}/refine", json={"message": message})


def undo(client, trip_id: int):
    return client.post(f"{plan_url(trip_id)}/undo")


def plan_shape(plan: dict) -> list:
    """Days and activities without database ids, which change when a plan is saved again."""
    return [
        {
            "date": day["date"],
            "base_city": day["base_city"],
            "in_transit": day["in_transit"],
            "activities": [{k: v for k, v in a.items() if k != "id"} for a in day["activities"]],
        }
        for day in plan["days"]
    ]


def cost_lines(plan: dict, source: str) -> list[tuple]:
    return sorted(
        (item["category"], item["description"], item["amount"])
        for item in plan["cost_items"]
        if item["source"] == source
    )


def activity_names(plan: dict) -> list[str]:
    return [a["name"] for day in plan["days"] for a in day["activities"]]


def refuse_ai_and_google(monkeypatch) -> None:
    """From here on, any Gemini or geocoding call fails the test."""

    def refuse(*args, **kwargs):
        pytest.fail("Undo must not call Gemini or Google")

    monkeypatch.setattr(llm, "get_gemini_client", refuse)
    monkeypatch.setattr(geocoding, "locate_activities", refuse)


def start_with_one_change(client, monkeypatch, *more_responses) -> tuple[int, dict]:
    """A trip with a generated plan and one chat change. Returns the trip id and the plan before the change."""
    use_fake_gemini(monkeypatch, FIRST_PLAN, FIRST_CHANGE, *more_responses)
    register(client)
    trip_id = create_trip(client)
    first = client.post(plan_url(trip_id)).json()
    assert refine(client, trip_id).status_code == 200
    return trip_id, first


# --- Access ---------------------------------------------------------------
def test_undo_requires_login(client):
    assert client.post("/api/trips/1/plan/undo").status_code == 401


def test_undo_on_another_users_trip_returns_404(client, monkeypatch):
    trip_id, _ = start_with_one_change(client, monkeypatch)

    client.post("/api/auth/logout")
    register(client, email="second@example.com")

    assert undo(client, trip_id).status_code == 404

    # The owner can still undo.
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": VALID_USER["email"], "password": VALID_USER["password"]})
    assert client.get(plan_url(trip_id)).json()["can_undo"] is True


def test_undo_on_a_trip_without_a_plan_returns_404(client):
    register(client)
    trip_id = create_trip(client)

    r = undo(client, trip_id)

    assert r.status_code == 404
    assert r.json()["detail"] == NOTHING_TO_UNDO


# --- Undo -----------------------------------------------------------------
def test_a_fresh_plan_has_nothing_to_undo(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    plan = client.post(plan_url(trip_id)).json()
    assert plan["can_undo"] is False

    r = undo(client, trip_id)
    assert r.status_code == 404
    assert r.json()["detail"] == NOTHING_TO_UNDO


def test_undo_brings_back_the_plan_before_the_chat_change(client, monkeypatch):
    trip_id, first = start_with_one_change(client, monkeypatch)
    changed = client.get(plan_url(trip_id)).json()
    assert changed["can_undo"] is True
    assert "Free evening walk" in activity_names(changed)

    refuse_ai_and_google(monkeypatch)
    r = undo(client, trip_id)

    assert r.status_code == 200
    restored = r.json()
    assert plan_shape(restored) == plan_shape(first)
    assert restored["total_estimated_cost"] == first["total_estimated_cost"] == 97.0
    assert restored["can_undo"] is False
    assert client.get(plan_url(trip_id)).json() == restored  # saved, not just returned

    again = undo(client, trip_id)
    assert again.status_code == 404
    assert again.json()["detail"] == NOTHING_TO_UNDO


def test_undo_restores_map_coordinates_without_looking_them_up(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, FIRST_CHANGE)
    fake_google(
        monkeypatch,
        {
            "Art Institute address, Chicago, IL": found(*ART),
            "Deep-dish lunch address, Chicago, IL": found(41.89, -87.63),
            "Lakefront walk address, Chicago, IL": found(41.88, -87.61),
            "Jazz club address, Chicago, IL": found(*JAZZ),
        },
    )
    register(client)
    trip_id = create_trip(client)
    first = client.post(plan_url(trip_id)).json()
    refine(client, trip_id)

    refuse_ai_and_google(monkeypatch)
    restored = undo(client, trip_id).json()

    assert coordinates(restored) == coordinates(first)
    assert coordinates(restored)["Jazz club"] == JAZZ


def test_only_the_last_chat_change_can_be_undone(client, monkeypatch):
    trip_id, _ = start_with_one_change(client, monkeypatch, SECOND_CHANGE)
    after_first_change = client.get(plan_url(trip_id)).json()
    assert refine(client, trip_id, "Cheaper lunch on day one.").status_code == 200

    refuse_ai_and_google(monkeypatch)
    restored = undo(client, trip_id).json()

    assert plan_shape(restored) == plan_shape(after_first_change)
    assert "Free evening walk" in activity_names(restored)
    assert "Food market lunch" not in activity_names(restored)
    assert undo(client, trip_id).status_code == 404  # one level only


# --- Other changes clear the undo -----------------------------------------
def test_generating_a_new_plan_clears_undo(client, monkeypatch):
    trip_id, _ = start_with_one_change(client, monkeypatch, SECOND_PLAN)

    plan = client.post(plan_url(trip_id)).json()

    assert plan["can_undo"] is False
    assert undo(client, trip_id).status_code == 404
    assert activity_names(client.get(plan_url(trip_id)).json()) == ["Field Museum", "Hot dog stand"]


def test_accepting_an_alternative_clears_undo(client, monkeypatch):
    trip_id, _ = start_with_one_change(client, monkeypatch, SECOND_PLAN)
    alternative = client.post(f"{plan_url(trip_id)}/alternative").json()

    plan = client.post(f"{plan_url(trip_id)}/alternative/{alternative['id']}/accept").json()

    assert plan["can_undo"] is False
    assert undo(client, trip_id).status_code == 404


def test_swapping_an_activity_clears_undo(client, monkeypatch):
    replacement = activity("Field Museum", "sightseeing", 50, start="09:00", minutes=120, travel=20)
    trip_id, _ = start_with_one_change(client, monkeypatch, replacement)
    selected = client.get(plan_url(trip_id)).json()["days"][0]["activities"][0]

    r = client.post(f"{plan_url(trip_id)}/activities/{selected['id']}/swap")

    assert r.status_code == 200
    assert r.json()["can_undo"] is False
    assert undo(client, trip_id).status_code == 404


def test_generating_and_rejecting_an_alternative_keeps_undo(client, monkeypatch):
    trip_id, first = start_with_one_change(client, monkeypatch, SECOND_PLAN)

    alternative = client.post(f"{plan_url(trip_id)}/alternative").json()
    assert client.get(plan_url(trip_id)).json()["can_undo"] is True

    assert client.delete(f"{plan_url(trip_id)}/alternative/{alternative['id']}").status_code == 204
    assert client.get(plan_url(trip_id)).json()["can_undo"] is True

    restored = undo(client, trip_id).json()
    assert plan_shape(restored) == plan_shape(first)


def test_undo_clears_an_open_alternative(client, monkeypatch):
    trip_id, _ = start_with_one_change(client, monkeypatch, SECOND_PLAN)
    client.post(f"{plan_url(trip_id)}/alternative")

    assert undo(client, trip_id).status_code == 200

    assert client.get(f"{plan_url(trip_id)}/alternative").json() is None


# --- The traveler's own choices -------------------------------------------
def chosen_hotels(trip_id: int) -> list[str]:
    db = next(app.dependency_overrides[get_db]())
    try:
        return list(db.scalars(select(TripLodging.place_id).where(TripLodging.trip_id == trip_id)))
    finally:
        db.close()


def test_undo_keeps_own_expenses_and_hotel_choice(client, monkeypatch):
    trip_id, first = start_with_one_change(client, monkeypatch)
    add_user_line(trip_id, category="food", amount=45.0)
    add_lodging_rows(trip_id, place_id="hotel-1")
    own_lines = cost_lines(client.get(plan_url(trip_id)).json(), "user")

    restored = undo(client, trip_id).json()

    assert cost_lines(restored, "user") == own_lines
    assert ("food", None, 45.0) in own_lines
    assert ("lodging", "Lodging", 560.0) in own_lines
    assert chosen_hotels(trip_id) == ["hotel-1"]
    # The plan's own cost lines are rebuilt from the restored plan.
    assert cost_lines(restored, "plan") == cost_lines(first, "plan")


# --- A failed chat change -------------------------------------------------
def test_failed_chat_change_keeps_nothing_to_undo(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, "not valid JSON")
    register(client)
    trip_id = create_trip(client)
    client.post(plan_url(trip_id))

    assert refine(client, trip_id).status_code == 503

    assert client.get(plan_url(trip_id)).json()["can_undo"] is False


def test_failed_chat_change_keeps_the_earlier_undo(client, monkeypatch):
    trip_id, first = start_with_one_change(client, monkeypatch, "not valid JSON")

    assert refine(client, trip_id, "Add more museums.").status_code == 503

    assert client.get(plan_url(trip_id)).json()["can_undo"] is True
    assert plan_shape(undo(client, trip_id).json()) == plan_shape(first)
