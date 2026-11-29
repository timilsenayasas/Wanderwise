"""A17: Secure read-only trip sharing."""

import secrets

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database import DbSession
from app.models import Trip, TripShare
from app.plans import load_plan
from app.routers.trips import get_own_trip
from app.schemas import (
    TripShareOut,
    SharedTripOut,
    SharedItineraryDay,
    ItineraryActivity,
)
from app.security import CurrentUser


router = APIRouter(prefix="/api", tags=["sharing"])


@router.get(
    "/trips/{trip_id}/share",
    response_model=TripShareOut,
)
def get_share(trip_id: int, user: CurrentUser, db: DbSession):
    trip = get_own_trip(trip_id, user, db)

    share = db.scalar(
        select(TripShare).where(TripShare.trip_id == trip.id)
    )

    return TripShareOut(
        enabled=share is not None,
        token=share.token if share else None,
    )


@router.post(
    "/trips/{trip_id}/share",
    response_model=TripShareOut,
)
def enable_share(trip_id: int, user: CurrentUser, db: DbSession):
    trip = get_own_trip(trip_id, user, db)

    if load_plan(trip, db) is None:
        raise HTTPException(
            status_code=400,
            detail="Generate an itinerary before sharing.",
        )

    share = db.scalar(
        select(TripShare).where(TripShare.trip_id == trip.id)
    )

    if share is None:
        share = TripShare(
            trip_id=trip.id,
            token=secrets.token_urlsafe(32),
        )
        db.add(share)

        try:
            db.commit()
            db.refresh(share)
        except IntegrityError:
            db.rollback()
            share = db.scalar(
                select(TripShare).where(
                    TripShare.trip_id == trip.id
                )
            )
            if share is None:
                raise HTTPException(
                    status_code=503,
                    detail="Could not create sharing link. Please retry.",
                )

    return TripShareOut(enabled=True, token=share.token)


@router.delete(
    "/trips/{trip_id}/share",
    status_code=204,
)
def disable_share(trip_id: int, user: CurrentUser, db: DbSession):
    trip = get_own_trip(trip_id, user, db)

    share = db.scalar(
        select(TripShare).where(TripShare.trip_id == trip.id)
    )

    if share is not None:
        db.delete(share)
        db.commit()

    return Response(status_code=204)


@router.get(
    "/shared/{token}",
    response_model=SharedTripOut,
)
def view_shared_trip(
    token: str,
    db: DbSession,
    response: Response,
):
    if len(token) != 43:
        raise HTTPException(
            status_code=404,
            detail="Sharing link not found or disabled.",
        )

    trip = db.scalar(
        select(Trip)
        .join(TripShare, TripShare.trip_id == Trip.id)
        .where(TripShare.token == token)
    )

    if trip is None:
        raise HTTPException(
            status_code=404,
            detail="Sharing link not found or disabled.",
        )

    plan = load_plan(trip, db)

    if plan is None:
        raise HTTPException(
            status_code=404,
            detail="Shared itinerary not available.",
        )

    response.headers["Cache-Control"] = "no-store"

    return SharedTripOut(
        destination=trip.destination,
        origin=trip.origin,
        start_date=trip.start_date,
        end_date=trip.end_date,
        travelers=trip.travelers,
        currency=plan.currency,
        total_estimated_cost=plan.total_estimated_cost,
        days=[
            SharedItineraryDay(
                day_number=day.day_number,
                date=day.date,
                base_city=day.base_city,
                in_transit=day.in_transit,
                activities=[
                    ItineraryActivity.model_validate(
                        activity.model_dump()
                    )
                    for activity in day.activities
                ],
            )
            for day in plan.days
        ],
    )