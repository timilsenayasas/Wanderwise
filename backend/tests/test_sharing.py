"""A17: Secure read-only trip sharing tests."""

import pytest
from sqlalchemy import select

from app.database import get_db
from app.main import app
from app.models import Trip, TripShare, CostItem
from app.plans import save_plan
from app.schemas import ItineraryResponse
from conftest import register


def create_trip(client):
    response = client.post(
        "/api/trips",
        json={
            "origin": "Dallas",
            "destination": "Chicago",
            "start_date": "2026-12-10",
            "end_date": "2026-12-10",
            "travelers": 2,
            "budget": 1200,
            "interests": ["food", "museums"],
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


@pytest.fixture
def saved_trip(client):
    assert register(client).status_code in (200, 201)
    trip_id = create_trip(client)

    itinerary = ItineraryResponse.model_validate({
        "destination": "Chicago",
        "currency": "USD",
        "total_estimated_cost": 50,
        "days": [{
            "date": "2026-12-10",
            "activities": [{
                "start_time": "09:00",
                "duration_minutes": 120,
                "name": "Art Institute",
                "category": "sightseeing",
                "location": "Chicago",
                "description": "Visit the museum",
                "estimated_cost": 50,
                "travel_time_to_next_minutes": 0,
            }],
        }],
    })

    session = app.dependency_overrides[get_db]()
    db = next(session)

    try:
        trip = db.get(Trip, trip_id)
        save_plan(trip, itinerary, db)

        db.add(CostItem(
            trip_id=trip_id,
            category="other",
            description="Private personal expense",
            amount=100,
            source="user",
        ))

        db.commit()
    finally:
        session.close()

    return trip_id


def share_path(trip_id):
    return f"/api/trips/{trip_id}/share"


def enable(client, trip_id):
    response = client.post(share_path(trip_id))
    assert response.status_code == 200
    assert response.json()["enabled"] is True
    return response.json()["token"]


def test_sharing_disabled_by_default(client, saved_trip):
    response = client.get(share_path(saved_trip))
    assert response.status_code == 200
    assert response.json() == {
        "enabled": False,
        "token": None,
    }


def test_owner_can_enable_sharing(client, saved_trip):
    token = enable(client, saved_trip)
    assert len(token) == 43
    assert token != str(saved_trip)

    response = client.get(share_path(saved_trip))
    assert response.json()["token"] == token


def test_enabling_twice_keeps_same_token(client, saved_trip):
    first = enable(client, saved_trip)
    second = enable(client, saved_trip)
    assert first == second


def test_public_view_without_login(client, saved_trip):
    token = enable(client, saved_trip)
    client.cookies.clear()

    response = client.get(f"/api/shared/{token}")

    assert response.status_code == 200
    data = response.json()

    assert data["destination"] == "Chicago"
    assert data["total_estimated_cost"] == 50
    assert data["days"][0]["activities"][0]["name"] == "Art Institute"
    assert response.headers["cache-control"] == "no-store"


def test_public_view_excludes_private_data(client, saved_trip):
    token = enable(client, saved_trip)
    client.cookies.clear()

    response = client.get(f"/api/shared/{token}")
    assert response.status_code == 200

    data = response.json()

    for field in (
        "id", "trip_id", "user_id", "email",
        "password_hash", "budget", "cost_items", "token",
    ):
        assert field not in data

    assert "id" not in data["days"][0]
    assert "id" not in data["days"][0]["activities"][0]
    assert "Private personal expense" not in response.text


def test_owner_can_disable_sharing(client, saved_trip):
    token = enable(client, saved_trip)

    response = client.delete(share_path(saved_trip))
    assert response.status_code == 204

    assert client.get(f"/api/shared/{token}").status_code == 404
    assert client.get(share_path(saved_trip)).json()["enabled"] is False


def test_reenable_creates_new_token(client, saved_trip):
    old_token = enable(client, saved_trip)
    client.delete(share_path(saved_trip))

    new_token = enable(client, saved_trip)

    assert old_token != new_token
    assert client.get(f"/api/shared/{old_token}").status_code == 404
    assert client.get(f"/api/shared/{new_token}").status_code == 200


def test_invalid_tokens_return_404(client):
    assert client.get("/api/shared/invalid").status_code == 404
    assert client.get("/api/shared/" + "x" * 43).status_code == 404


def test_sharing_management_requires_login(client, saved_trip):
    client.cookies.clear()

    for method in ("get", "post", "delete"):
        response = getattr(client, method)(share_path(saved_trip))
        assert response.status_code == 401


def test_other_user_cannot_manage_sharing(client, saved_trip):
    token = enable(client, saved_trip)
    client.cookies.clear()

    assert register(
        client,
        email="second@example.com",
    ).status_code in (200, 201)

    for method in ("get", "post", "delete"):
        response = getattr(client, method)(share_path(saved_trip))
        assert response.status_code == 404

    assert client.get(f"/api/shared/{token}").status_code == 200


def test_public_link_cannot_edit_trip(client, saved_trip):
    token = enable(client, saved_trip)
    client.cookies.clear()

    assert client.delete(f"/api/shared/{token}").status_code == 405
    assert client.put(f"/api/shared/{token}", json={}).status_code == 405
    assert client.delete(f"/api/trips/{saved_trip}").status_code == 401


def test_deleting_trip_invalidates_link(client, saved_trip):
    token = enable(client, saved_trip)

    assert client.delete(f"/api/trips/{saved_trip}").status_code == 204
    assert client.get(f"/api/shared/{token}").status_code == 404

    session = app.dependency_overrides[get_db]()
    db = next(session)

    try:
        assert db.scalar(
            select(TripShare).where(TripShare.token == token)
        ) is None
    finally:
        session.close()


def test_cannot_share_without_itinerary(client):
    assert register(client).status_code in (200, 201)
    trip_id = create_trip(client)

    assert client.post(share_path(trip_id)).status_code == 400


def test_shared_link_only_returns_selected_trip(client, saved_trip):
    token = enable(client, saved_trip)
    other_trip_id = create_trip(client)
    assert other_trip_id != saved_trip

    client.cookies.clear()

    response = client.get(f"/api/shared/{token}")
    assert response.status_code == 200
    assert len(response.json()["days"]) == 1
    assert client.get("/api/trips").status_code == 401