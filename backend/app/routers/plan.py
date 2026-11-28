"""F3/A1: generate a trip's AI itinerary, save it with the trip (with map locations, A12), and load it back."""

from fastapi import APIRouter, HTTPException, status

from app.database import DbSession
from app.models import Trip
from app.plans import has_plan, load_plan, save_plan
from app.routers.trips import get_own_trip
from app.schemas import ItineraryResponse, RefinePlanIn, SavedPlanOut, TripPlanRequest
from app.security import CurrentUser
from app.services import geocoding, llm, refinement

router = APIRouter(prefix="/api/trips", tags=["ai plan"])


def plan_request(trip: Trip) -> TripPlanRequest:
    """Build the generator's input from the trip's own fields, or 422 if it can't be planned."""
    missing = []
    if not trip.budget or trip.budget <= 0:
        missing.append("a budget")
    if not trip.interests:
        missing.append("at least one interest")
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Add {' and '.join(missing)} to this trip to generate a plan.",
        )

    return TripPlanRequest(
        origin=trip.origin,
        destination=trip.destination,
        start_date=trip.start_date,
        end_date=trip.end_date,
        travelers=trip.travelers,
        budget=trip.budget,
        interests=trip.interests.split(","),
    )


@router.get("/{trip_id}/plan", response_model=SavedPlanOut | None)
def get_plan(trip_id: int, user: CurrentUser, db: DbSession) -> SavedPlanOut | None:
    """The trip's saved plan, or null if none has been generated yet."""
    return load_plan(get_own_trip(trip_id, user, db), db)


@router.post("/{trip_id}/plan", response_model=SavedPlanOut)
def generate_plan(trip_id: int, user: CurrentUser, db: DbSession) -> SavedPlanOut:
    """Generate a plan from the trip's details and save it, replacing any earlier plan."""
    trip = get_own_trip(trip_id, user, db)
    body = plan_request(trip)

    # Regenerating should give a new plan, not the cached copy of the old one.
    use_cache = not has_plan(trip, db)
    try:
        # Called through the module so tests can swap in a fake generator.
        itinerary = llm.generate_itinerary(body, use_cache=use_cache)
    except llm.LLMServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": exc.message,
                "retry": exc.retry,
            },
        ) from exc

    # Map locations (A12), looked up before anything is replaced. A failed lookup only leaves a stop off the map.
    coordinates = geocoding.locate_activities(itinerary, trip.destination)

    # Only replace the saved plan once a new one was generated.
    save_plan(trip, itinerary, db, coordinates)
    db.commit()

    return load_plan(trip, db)


@router.post("/{trip_id}/plan/refine", response_model=SavedPlanOut)
def refine_plan(
    trip_id: int,
    body: RefinePlanIn,
    user: CurrentUser,
    db: DbSession,
) -> SavedPlanOut:
    """Refine a saved itinerary using the traveler's message."""

    trip = get_own_trip(trip_id, user, db)

    existing_plan = load_plan(trip, db)
    if existing_plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This trip does not have a saved itinerary.",
        )

    current_itinerary = ItineraryResponse.model_validate(
        existing_plan.model_dump()
    )

    try:
        updated_itinerary = refinement.refine_itinerary(
            current_itinerary,
            body.message,
        )
    except llm.LLMServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": exc.message,
                "retry": exc.retry,
            },
        ) from exc

    coordinates = geocoding.locate_activities(
        updated_itinerary,
        trip.destination,
    )

    save_plan(trip, updated_itinerary, db, coordinates)
    db.commit()

    return load_plan(trip, db)
# --- A16: Swap an individual activity -------------------------------------

from sqlalchemy import delete, select

from app.models import Activity, CostItem, TripDay, PLAN_SOURCE
from app.plans import build_cost_items
from app.services import activity_swap


@router.post(
    "/{trip_id}/plan/activities/{activity_id}/swap",
    response_model=SavedPlanOut,
)
def swap_plan_activity(
    trip_id: int,
    activity_id: int,
    user: CurrentUser,
    db: DbSession,
) -> SavedPlanOut:
    """Replace one activity while preserving the rest of the itinerary."""

    trip = get_own_trip(trip_id, user, db)
    existing_plan = load_plan(trip, db)

    if existing_plan is None:
        raise HTTPException(
            status_code=404,
            detail="This trip does not have a saved itinerary.",
        )

    selected_day = None
    selected_activity = None

    for day in existing_plan.days:
        for activity in day.activities:
            if activity.id == activity_id:
                selected_day = day
                selected_activity = activity
                break
        if selected_activity is not None:
            break

    if selected_activity is None:
        raise HTTPException(
            status_code=404,
            detail="Activity not found in this trip.",
        )

    current_itinerary = ItineraryResponse.model_validate(
        existing_plan.model_dump()
    )

    try:
        replacement = activity_swap.swap_activity(
            current_itinerary,
            selected_activity,
            str(selected_day.date),
            trip.travelers,
            selected_day.base_city,
        )
    except llm.LLMServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "message": exc.message,
                "retry": exc.retry,
            },
        ) from exc

    # Look up only the replacement activity's coordinates.
    replacement_itinerary = current_itinerary.model_copy(
        update={
            "days": [
                day.model_copy(update={"activities": [replacement]})
                for day in current_itinerary.days
                if day.date == selected_day.date
            ]
        }
    )

    coordinates = geocoding.locate_activities(
        replacement_itinerary,
        selected_day.base_city or trip.destination,
    )

    latitude, longitude = coordinates.get(
        replacement.location.strip(),
        (None, None),
    )

    # Verify that the activity belongs to the current trip.
    row = db.scalar(
        select(Activity)
        .join(TripDay, Activity.trip_day_id == TripDay.id)
        .where(
            Activity.id == activity_id,
            TripDay.trip_id == trip.id,
        )
    )

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Activity not found in this trip.",
        )

    # Update only the selected activity.
    row.name = replacement.name[:200]
    row.description = replacement.description
    row.location = replacement.location[:255]
    row.estimated_cost = replacement.estimated_cost
    row.travel_minutes_to_next = (
        replacement.travel_time_to_next_minutes
    )
    row.latitude = latitude
    row.longitude = longitude

    db.flush()

    # Recalculate AI-generated costs without deleting personal
    # expenses or lodging selections.
    updated_plan = load_plan(trip, db)

    updated_itinerary = ItineraryResponse.model_validate(
        updated_plan.model_dump()
    )

    db.execute(
        delete(CostItem).where(
            CostItem.trip_id == trip.id,
            CostItem.source == PLAN_SOURCE,
        )
    )

    db.add_all(build_cost_items(trip, updated_itinerary))
    db.commit()

    return load_plan(trip, db)