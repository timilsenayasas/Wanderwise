"""F3/A1 trip plan: generate, save, reload, replace. Gemini is faked so no API key is needed."""

import json

from conftest import register
from sqlalchemy import func, select

from app.config import settings
from app.database import get_db
from app.main import app
from app.models import Activity, CostItem, TripDay
from app.plans import duration_minutes, end_time
from app.services import llm

VALID_TRIP = {
    "origin": "Dallas, TX",
    "destination": "Chicago, IL",
    "start_date": "2026-10-10",
    "end_date": "2026-10-11",
    "travelers": 2,
    "budget": 1200,
    "interests": ["food", "museums"],
}


def activity(name, category, cost, start="09:00", minutes=60, travel=0):
    return {
        "start_time": start,
        "duration_minutes": minutes,
        "name": name,
        "category": category,
        "location": f"{name} address",
        "description": f"About {name}.",
        "estimated_cost": cost,
        "travel_time_to_next_minutes": travel,
    }


FIRST_PLAN = {
    "destination": "Chicago, IL",
    "currency": "USD",
    "total_estimated_cost": 97.0,
    "days": [
        {
            "date": "2026-10-10",
            "activities": [
                activity("Art Institute", "sightseeing", 32, start="9:00", minutes=120, travel=15),
                activity("Deep-dish lunch", "meal", 25, start="12:00"),
            ],
        },
        {
            "date": "2026-10-11",
            "activities": [
                activity("Lakefront walk", "nature", 0, start="10:00"),
                activity("Jazz club", "Meal", 40, start="23:00", minutes=120),
            ],
        },
    ],
}

SECOND_PLAN = {
    "destination": "Chicago, IL",
    "currency": "USD",
    "total_estimated_cost": 30.0,
    "days": [
        {"date": "2026-10-10", "activities": [activity("Field Museum", "sightseeing", 30)]},
        {"date": "2026-10-11", "activities": [activity("Hot dog stand", "meal", 0)]},
    ],
}


class FakeGeminiResponse:
    def __init__(self, text):
        self.text = text
        self.usage_metadata = None


def use_fake_gemini(monkeypatch, *responses):
    """Gemini returns these plans (dicts) or raw strings in order. Returns the prompts it received."""
    remaining = iter(responses)
    prompts = []

    class FakeModels:
        def generate_content(self, **kwargs):
            prompts.append(kwargs["contents"])
            response = next(remaining)
            text = response if isinstance(response, str) else json.dumps(response)
            return FakeGeminiResponse(text)

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr(llm, "get_gemini_client", lambda: FakeClient())
    llm.itinerary_cache.clear()
    return prompts


def count_rows(model) -> int:
    db = next(app.dependency_overrides[get_db]())
    try:
        return db.scalar(select(func.count()).select_from(model))
    finally:
        db.close()


def plan_row_counts() -> tuple[int, int, int]:
    return count_rows(TripDay), count_rows(Activity), count_rows(CostItem)


def create_trip(client, **overrides) -> int:
    return client.post("/api/trips", json={**VALID_TRIP, **overrides}).json()["id"]


def add_user_line(trip_id: int, category="lodging", amount=300.0, trip_date=None) -> None:
    """A traveler's own cost line, written straight to the database."""
    db = next(app.dependency_overrides[get_db]())
    try:
        db.add(CostItem(trip_id=trip_id, source="user", category=category, amount=amount, trip_date=trip_date))
        db.commit()
    finally:
        db.close()


# --- Access ---------------------------------------------------------------
def test_plan_requires_login(client):
    assert client.get("/api/trips/1/plan").status_code == 401
    assert client.post("/api/trips/1/plan").status_code == 401


def test_another_users_plan_returns_404(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)
    client.post(f"/api/trips/{trip_id}/plan")

    client.post("/api/auth/logout")
    register(client, email="second@example.com")

    assert client.get(f"/api/trips/{trip_id}/plan").status_code == 404
    assert client.post(f"/api/trips/{trip_id}/plan").status_code == 404
    assert plan_row_counts() == (2, 4, 2)  # first user's plan untouched


def test_missing_trip_returns_404(client):
    register(client)

    assert client.get("/api/trips/999/plan").status_code == 404


# --- Save and reload ------------------------------------------------------
def test_new_trip_has_no_plan(client):
    register(client)
    trip_id = create_trip(client)

    r = client.get(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 200
    assert r.json() is None


def test_generate_saves_the_plan(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 200
    plan = r.json()
    assert plan["trip_id"] == trip_id
    assert plan["currency"] == "USD"
    assert [day["day_number"] for day in plan["days"]] == [1, 2]
    assert [day["date"] for day in plan["days"]] == ["2026-10-10", "2026-10-11"]

    museum = plan["days"][0]["activities"][0]
    assert museum["name"] == "Art Institute"
    assert museum["start_time"] == "09:00"  # "9:00" normalised
    assert museum["end_time"] == "11:00"
    assert museum["duration_minutes"] == 120
    assert museum["travel_time_to_next_minutes"] == 15
    assert museum["location"] == "Art Institute address"
    assert museum["latitude"] is None and museum["longitude"] is None

    jazz = plan["days"][1]["activities"][1]
    assert jazz["end_time"] == "01:00"  # wraps past midnight
    assert jazz["duration_minutes"] == 120

    assert plan_row_counts() == (2, 4, 2)


def test_saved_plan_is_returned_after_reload(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)
    generated = client.post(f"/api/trips/{trip_id}/plan").json()

    r = client.get(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 200
    assert r.json() == generated


def test_cost_items_match_the_plan(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    plan = client.post(f"/api/trips/{trip_id}/plan").json()

    lines = {item["category"]: (item["amount"], item["description"]) for item in plan["cost_items"]}
    # "meal" and "Meal" -> food; sightseeing and the $0 nature walk -> activities.
    assert lines == {"activities": (32.0, "2 activities"), "food": (65.0, "2 activities")}
    assert {item["source"] for item in plan["cost_items"]} == {"plan"}
    assert plan["total_estimated_cost"] == 97.0


def test_prompt_asks_for_costs_for_the_whole_group(client, monkeypatch):
    prompts = use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    client.post(f"/api/trips/{trip_id}/plan")

    assert "estimated_cost is the total for all travelers, not per person." in prompts[0]


# --- Replace --------------------------------------------------------------
def test_prompt_asks_for_each_days_base_city(client, monkeypatch):
    prompts = use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    client.post(f"/api/trips/{trip_id}/plan")

    assert "Give every day a base_city: the city or town where the traveler sleeps that night" in prompts[0]
    assert '"base_city": "string"' in prompts[0]


def test_each_days_base_city_is_saved_and_returned(client, monkeypatch):
    two_cities = {
        **FIRST_PLAN,
        "days": [
            {**FIRST_PLAN["days"][0], "base_city": "  Kathmandu,   Nepal "},
            {**FIRST_PLAN["days"][1], "base_city": "C" * 150},
        ],
    }
    use_fake_gemini(monkeypatch, two_cities)
    register(client)
    trip_id = create_trip(client)

    client.post(f"/api/trips/{trip_id}/plan")

    days = client.get(f"/api/trips/{trip_id}/plan").json()["days"]
    assert days[0]["base_city"] == "Kathmandu, Nepal"  # spaces tidied
    assert days[1]["base_city"] == "C" * 120  # capped at the column's length


def test_prompt_asks_which_nights_are_spent_travelling(client, monkeypatch):
    prompts = use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    client.post(f"/api/trips/{trip_id}/plan")

    assert "Set in_transit to true for a day whose night is spent travelling" in prompts[0]
    assert '"in_transit": false' in prompts[0]


def test_each_days_in_transit_mark_is_saved_and_returned(client, monkeypatch):
    flight_first = {**FIRST_PLAN, "days": [{**FIRST_PLAN["days"][0], "in_transit": True}, FIRST_PLAN["days"][1]]}
    use_fake_gemini(monkeypatch, flight_first)
    register(client)
    trip_id = create_trip(client)

    client.post(f"/api/trips/{trip_id}/plan")

    assert [day["in_transit"] for day in client.get(f"/api/trips/{trip_id}/plan").json()["days"]] == [True, False]


def test_a_plan_without_base_cities_still_saves(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN)  # no base_city, like plans from before multi-city
    register(client)
    trip_id = create_trip(client)

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 200
    assert [day["base_city"] for day in r.json()["days"]] == [None, None]
    assert [day["in_transit"] for day in r.json()["days"]] == [False, False]  # nothing said: a hotel night


def test_a_blank_base_city_counts_as_none(client, monkeypatch):
    blank = {**FIRST_PLAN, "days": [{**day, "base_city": "   "} for day in FIRST_PLAN["days"]]}
    use_fake_gemini(monkeypatch, blank)
    register(client)
    trip_id = create_trip(client)

    days = client.post(f"/api/trips/{trip_id}/plan").json()["days"]

    assert {day["base_city"] for day in days} == {None}


def test_regenerate_replaces_the_plan(client, monkeypatch):
    prompts = use_fake_gemini(monkeypatch, FIRST_PLAN, SECOND_PLAN)
    register(client)
    trip_id = create_trip(client)
    client.post(f"/api/trips/{trip_id}/plan")

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 200
    assert len(prompts) == 2  # asked Gemini again instead of reusing the cached plan
    names = [a["name"] for day in r.json()["days"] for a in day["activities"]]
    assert names == ["Field Museum", "Hot dog stand"]
    assert plan_row_counts() == (2, 2, 1)
    assert client.get(f"/api/trips/{trip_id}/plan").json() == r.json()


def test_regenerate_keeps_user_cost_lines(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, SECOND_PLAN)
    register(client)
    trip_id = create_trip(client)
    client.post(f"/api/trips/{trip_id}/plan")
    add_user_line(trip_id)

    plan = client.post(f"/api/trips/{trip_id}/plan").json()

    lines = [(item["source"], item["amount"]) for item in plan["cost_items"]]
    assert sorted(lines) == [("plan", 30.0), ("user", 300.0)]  # old plan lines gone, user line kept
    assert count_rows(CostItem) == 2


def test_plans_for_two_trips_are_kept_apart(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, SECOND_PLAN)
    register(client)
    first = create_trip(client)
    second = create_trip(client, destination="Milwaukee, WI")
    client.post(f"/api/trips/{first}/plan")
    client.post(f"/api/trips/{second}/plan")

    assert len(client.get(f"/api/trips/{first}/plan").json()["days"][0]["activities"]) == 2
    assert len(client.get(f"/api/trips/{second}/plan").json()["days"][0]["activities"]) == 1


def test_gemini_error_keeps_the_old_plan(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, "this is not valid JSON")
    register(client)
    trip_id = create_trip(client)
    saved = client.post(f"/api/trips/{trip_id}/plan").json()

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 503
    assert r.json()["detail"] == {
        "message": "The itinerary service returned invalid data. Please retry.",
        "retry": True,
    }
    assert client.get(f"/api/trips/{trip_id}/plan").json() == saved


def test_deleting_a_trip_deletes_its_plan_and_cost_lines(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)
    client.post(f"/api/trips/{trip_id}/plan")
    add_user_line(trip_id)

    client.delete(f"/api/trips/{trip_id}")

    assert plan_row_counts() == (0, 0, 0)


# --- Errors ---------------------------------------------------------------
def test_trip_without_budget_or_interests_returns_422(client, monkeypatch):
    prompts = use_fake_gemini(monkeypatch)
    register(client)
    trip_id = create_trip(client, budget=None, interests=[])

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 422
    assert r.json()["detail"] == "Add a budget and at least one interest to this trip to generate a plan."
    assert prompts == []


def test_without_api_key_returns_503(client, monkeypatch):
    register(client)
    trip_id = create_trip(client)
    monkeypatch.setattr(settings, "llm_api_key", "")
    llm.itinerary_cache.clear()

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 503
    assert r.json()["detail"] == {
        "message": "AI planning isn't configured.",
        "retry": False,
    }


def test_gemini_service_error_returns_503(client, monkeypatch):
    register(client)
    trip_id = create_trip(client)

    def fake_generate(_trip, use_cache=True):
        raise llm.LLMServiceError("The itinerary service is temporarily unavailable. Please retry.")

    monkeypatch.setattr(llm, "generate_itinerary", fake_generate)

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 503
    assert r.json()["detail"]["retry"] is True
    assert plan_row_counts() == (0, 0, 0)


def test_bad_start_time_is_rejected(client, monkeypatch):
    bad_plan = {
        **SECOND_PLAN,
        "days": [{"date": "2026-10-10", "activities": [activity("Brunch", "meal", 20, start="9am")]}],
    }
    use_fake_gemini(monkeypatch, bad_plan)
    register(client)
    trip_id = create_trip(client)

    r = client.post(f"/api/trips/{trip_id}/plan")

    assert r.status_code == 503
    assert r.json()["detail"]["message"] == "The itinerary service returned an invalid itinerary. Please retry."
    assert plan_row_counts() == (0, 0, 0)


# --- Time helpers ---------------------------------------------------------

def test_end_time_and_duration_round_trip():
    assert end_time("22:30", 120) == "00:30"
    assert duration_minutes("22:30", "00:30") == 120
    assert duration_minutes("08:00", "08:00") == 24 * 60


# --- A5: Prevent repeated activities ----------------------------------------

def test_duplicate_attractions_are_detected():
    """The same attraction on different days should be detected."""

    duplicate_plan = {
        **FIRST_PLAN,
        "days": [
            {
                "date": "2026-10-10",
                "activities": [
                    activity("Art Institute", "sightseeing", 32),
                ],
            },
            {
                "date": "2026-10-11",
                "activities": [
                    activity("Art Institute", "sightseeing", 32),
                ],
            },
        ],
    }

    itinerary = llm.ItineraryResponse.model_validate(duplicate_plan)
    duplicates = llm.find_duplicate_activities(itinerary)

    assert duplicates == ["Art Institute"]


def test_repeated_meals_and_transportation_are_allowed():
    """Meals and transportation can repeat across itinerary days."""

    repeated_plan = {
        **FIRST_PLAN,
        "days": [
            {
                "date": "2026-10-10",
                "activities": [
                    activity("Breakfast", "meal", 15),
                    activity("Airport transfer", "transportation", 30),
                ],
            },
            {
                "date": "2026-10-11",
                "activities": [
                    activity("Breakfast", "Meal", 15),
                    activity("Airport transfer", "Transportation", 30),
                ],
            },
        ],
    }

    itinerary = llm.ItineraryResponse.model_validate(repeated_plan)
    duplicates = llm.find_duplicate_activities(itinerary)

    assert duplicates == []


def test_duplicate_itinerary_is_saved_after_final_retry(client, monkeypatch, caplog):
    """Keep the valid plan if duplicates remain after both attempts."""

    duplicate_plan = {
        **FIRST_PLAN,
        "days": [
            {
                "date": "2026-10-10",
                "activities": [
                    activity("Art Institute", "sightseeing", 32),
                ],
            },
            {
                "date": "2026-10-11",
                "activities": [
                    activity("Art Institute", "sightseeing", 32),
                ],
            },
        ],
    }

    prompts = use_fake_gemini(monkeypatch, duplicate_plan, duplicate_plan)

    register(client)
    trip_id = create_trip(client)

    response = client.post(f"/api/trips/{trip_id}/plan")

    assert response.status_code == 200
    assert len(prompts) == 2
    assert plan_row_counts() == (2, 2, 1)
    assert "Keeping itinerary with repeated activities" in caplog.text
    assert client.get(f"/api/trips/{trip_id}/plan").json() == response.json()


def test_duplicate_itinerary_succeeds_after_retry(client, monkeypatch):
    """A valid second Gemini response should be saved successfully."""

    duplicate_plan = {
        **FIRST_PLAN,
        "days": [
            {
                "date": "2026-10-10",
                "activities": [
                    activity("Art Institute", "sightseeing", 32),
                ],
            },
            {
                "date": "2026-10-11",
                "activities": [
                    activity("Art Institute", "sightseeing", 32),
                ],
            },
        ],
    }

    prompts = use_fake_gemini(monkeypatch, duplicate_plan, FIRST_PLAN)

    register(client)
    trip_id = create_trip(client)

    response = client.post(f"/api/trips/{trip_id}/plan")

    assert response.status_code == 200
    assert len(prompts) == 2
    assert "Art Institute" in prompts[1]
    assert plan_row_counts() == (2, 4, 2)
    # --- A16: Swap individual activities -------------------------------------


def test_swap_activity_preserves_itinerary(client, monkeypatch):
    replacement = activity(
        "Field Museum", "sightseeing", 50,
        start="09:00", minutes=120, travel=20
    )

    prompts = use_fake_gemini(
        monkeypatch, FIRST_PLAN, replacement
    )

    register(client)
    trip_id = create_trip(client)
    add_user_line(trip_id, amount=300.0)

    url = f"/api/trips/{trip_id}/plan"
    original = client.post(url).json()
    selected = original["days"][0]["activities"][0]

    response = client.post(
        f"{url}/activities/{selected['id']}/swap"
    )

    assert response.status_code == 200
    updated = response.json()
    swapped = updated["days"][0]["activities"][0]

    assert swapped["name"] == "Field Museum"
    assert swapped["id"] == selected["id"]
    assert swapped["category"] == selected["category"]
    assert swapped["start_time"] == selected["start_time"]
    assert swapped["end_time"] == selected["end_time"]
    assert swapped["duration_minutes"] == selected["duration_minutes"]
    assert swapped["estimated_cost"] == 50

    # Other activities and days remain unchanged.
    assert updated["days"][0]["activities"][1:] == (
        original["days"][0]["activities"][1:]
    )
    assert updated["days"][1:] == original["days"][1:]
    assert updated["days"][0]["id"] == original["days"][0]["id"]

    # Budget reflects the replacement cost.
    assert updated["total_estimated_cost"] == 115.0

    costs = {
        (item["source"], item["category"]): item["amount"]
        for item in updated["cost_items"]
    }

    assert costs[("plan", "activities")] == 50.0
    assert costs[("plan", "food")] == 65.0
    assert costs[("user", "lodging")] == 300.0

    # Changes persist after reload.
    assert client.get(url).json() == updated
    assert len(prompts) == 2
    assert plan_row_counts() == (2, 4, 3)


def test_swap_rejects_duplicate_activity(client, monkeypatch):
    duplicate = activity(
        "Lakefront walk", "sightseeing", 20,
        start="09:00", minutes=120
    )

    use_fake_gemini(monkeypatch, FIRST_PLAN, duplicate)
    register(client)
    trip_id = create_trip(client)

    url = f"/api/trips/{trip_id}/plan"
    original = client.post(url).json()
    activity_id = original["days"][0]["activities"][0]["id"]

    response = client.post(
        f"{url}/activities/{activity_id}/swap"
    )

    assert response.status_code == 503
    assert client.get(url).json() == original


def test_swap_rejects_wrong_category(client, monkeypatch):
    replacement = activity(
        "New restaurant", "meal", 30,
        start="09:00", minutes=120
    )

    use_fake_gemini(monkeypatch, FIRST_PLAN, replacement)
    register(client)
    trip_id = create_trip(client)

    url = f"/api/trips/{trip_id}/plan"
    original = client.post(url).json()
    activity_id = original["days"][0]["activities"][0]["id"]

    response = client.post(
        f"{url}/activities/{activity_id}/swap"
    )

    assert response.status_code == 503
    assert client.get(url).json() == original


def test_swap_rejects_wrong_time_slot(client, monkeypatch):
    replacement = activity(
        "Field Museum", "sightseeing", 30,
        start="14:00", minutes=120
    )

    use_fake_gemini(monkeypatch, FIRST_PLAN, replacement)
    register(client)
    trip_id = create_trip(client)

    url = f"/api/trips/{trip_id}/plan"
    original = client.post(url).json()
    activity_id = original["days"][0]["activities"][0]["id"]

    response = client.post(
        f"{url}/activities/{activity_id}/swap"
    )

    assert response.status_code == 503
    assert client.get(url).json() == original


def test_swap_invalid_ai_response_keeps_plan(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, "invalid JSON")
    register(client)
    trip_id = create_trip(client)

    url = f"/api/trips/{trip_id}/plan"
    original = client.post(url).json()
    activity_id = original["days"][0]["activities"][0]["id"]

    response = client.post(
        f"{url}/activities/{activity_id}/swap"
    )

    assert response.status_code == 503
    assert client.get(url).json() == original


def test_swap_requires_login(client):
    response = client.post(
        "/api/trips/1/plan/activities/1/swap"
    )
    assert response.status_code == 401


def test_swap_another_users_activity_returns_404(
    client, monkeypatch
):
    prompts = use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    url = f"/api/trips/{trip_id}/plan"
    original = client.post(url).json()
    activity_id = original["days"][0]["activities"][0]["id"]

    client.post("/api/auth/logout")
    register(client, email="second@example.com")

    response = client.post(
        f"{url}/activities/{activity_id}/swap"
    )

    assert response.status_code == 404
    assert len(prompts) == 1


def test_swap_missing_activity_returns_404(client, monkeypatch):
    prompts = use_fake_gemini(monkeypatch, FIRST_PLAN)
    register(client)
    trip_id = create_trip(client)

    url = f"/api/trips/{trip_id}/plan"
    original = client.post(url).json()

    response = client.post(
        f"{url}/activities/999999/swap"
    )

    assert response.status_code == 404
    assert client.get(url).json() == original
    assert len(prompts) == 1


def test_swap_without_saved_plan_returns_404(client):
    register(client)
    trip_id = create_trip(client)

    response = client.post(
        f"/api/trips/{trip_id}/plan/activities/1/swap"
    )

    assert response.status_code == 404

# --- R7: Regenerate a plan to compare -------------------------------------

def test_alternative_does_not_replace_original(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, SECOND_PLAN)
    register(client)
    trip_id = create_trip(client)

    original = client.post(f"/api/trips/{trip_id}/plan").json()

    response = client.post(f"/api/trips/{trip_id}/plan/alternative")

    assert response.status_code == 200
    assert response.json()["itinerary"]["days"][0]["activities"][0]["name"] == "Field Museum"

    # Original itinerary remains unchanged.
    assert client.get(f"/api/trips/{trip_id}/plan").json() == original
    assert plan_row_counts() == (2, 4, 2)


def test_alternative_requires_existing_plan(client):
    register(client)
    trip_id = create_trip(client)

    response = client.post(f"/api/trips/{trip_id}/plan/alternative")

    assert response.status_code == 404
    assert plan_row_counts() == (0, 0, 0)


def test_alternative_requires_authentication(client):
    response = client.post("/api/trips/1/plan/alternative")

    assert response.status_code == 401

def test_accept_alternative_replaces_original(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, SECOND_PLAN)
    register(client)
    trip_id = create_trip(client)

    original = client.post(f"/api/trips/{trip_id}/plan").json()
    alternative = client.post(
        f"/api/trips/{trip_id}/plan/alternative"
    ).json()

    # Original remains saved until acceptance.
    assert client.get(f"/api/trips/{trip_id}/plan").json() == original

    response = client.post(
        f"/api/trips/{trip_id}/plan/alternative/{alternative['id']}/accept"
    )

    assert response.status_code == 200
    assert response.json()["days"][0]["activities"][0]["name"] == "Field Museum"
    assert client.get(f"/api/trips/{trip_id}/plan/alternative").json() is None


def test_reject_alternative_keeps_original(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, SECOND_PLAN)
    register(client)
    trip_id = create_trip(client)

    original = client.post(f"/api/trips/{trip_id}/plan").json()
    alternative = client.post(
        f"/api/trips/{trip_id}/plan/alternative"
    ).json()

    response = client.delete(
        f"/api/trips/{trip_id}/plan/alternative/{alternative['id']}"
    )

    assert response.status_code == 204
    assert client.get(f"/api/trips/{trip_id}/plan").json() == original
    assert client.get(f"/api/trips/{trip_id}/plan/alternative").json() is None

def test_alternative_can_be_retrieved(client, monkeypatch):
    use_fake_gemini(monkeypatch, FIRST_PLAN, SECOND_PLAN)
    register(client)
    trip_id = create_trip(client)

    client.post(f"/api/trips/{trip_id}/plan")

    generated = client.post(
        f"/api/trips/{trip_id}/plan/alternative"
    ).json()

    retrieved = client.get(
        f"/api/trips/{trip_id}/plan/alternative"
    )

    assert retrieved.status_code == 200
    assert retrieved.json() == generated
    assert retrieved.json()["itinerary"]["days"][0]["activities"][0]["name"] == "Field Museum"
