"""A16: Generate a replacement for one itinerary activity using Gemini."""

import json
import math

from google.genai import errors
from pydantic import ValidationError

from app.schemas import ItineraryActivity, ItineraryResponse
from app.services import llm


def normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def swap_activity(
    itinerary: ItineraryResponse,
    selected_activity: ItineraryActivity,
    activity_date: str,
    travelers: int,
    base_city: str | None = None,
) -> ItineraryActivity:
    """Generate and validate one alternative activity."""

    existing_names = {
        normalize(activity.name)
        for day in itinerary.days
        for activity in day.activities
    }

    prompt = f"""
You are the activity replacement service for WanderWise.

DESTINATION:
{itinerary.destination}

ACTIVITY CITY:
{base_city or itinerary.destination}

ACTIVITY DATE:
{activity_date}

NUMBER OF TRAVELERS:
{travelers}

CURRENT ITINERARY:
{itinerary.model_dump_json(indent=2)}

ACTIVITY TO REPLACE:
{selected_activity.model_dump_json(indent=2)}

INSTRUCTIONS:
- Suggest exactly one alternative activity.
- Keep the same category.
- Keep the same start time and duration.
- Choose a realistic activity in the same city.
- Do not suggest an activity already in the itinerary.
- Include a specific location and useful description.
- Keep the estimated cost realistic and nonnegative.
- Express the estimated cost in USD for all travelers combined.
- Estimate travel time to the next activity.
- Set latitude and longitude to null.
- Return only a valid JSON object matching the selected
  activity's structure.
- Do not return the entire itinerary or Markdown.
""".strip()

    client = llm.get_gemini_client()

    try:
        response = client.models.generate_content(
            model=llm.GEMINI_MODEL,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
    except (errors.APIError, TimeoutError) as exc:
        raise llm.LLMServiceError(
            "The activity swap service is unavailable. Please retry."
        ) from exc

    if not response.text:
        raise llm.LLMServiceError(
            "The activity swap service returned an empty response."
        )

    try:
        replacement = ItineraryActivity.model_validate(
            json.loads(response.text)
        )
    except (json.JSONDecodeError, ValidationError) as exc:
        raise llm.LLMServiceError(
            "The activity swap service returned invalid data."
        ) from exc

    if normalize(replacement.name) in existing_names:
        raise llm.LLMServiceError(
            "The suggested activity is already in your itinerary. Please retry."
        )

    if (
        normalize(replacement.category)
        != normalize(selected_activity.category)
        or replacement.start_time != selected_activity.start_time
        or replacement.duration_minutes
        != selected_activity.duration_minutes
    ):
        raise llm.LLMServiceError(
            "The suggested activity does not match the original time slot or category."
        )

    if (
        not replacement.name.strip()
        or not replacement.location.strip()
        or not replacement.description.strip()
        or not math.isfinite(replacement.estimated_cost)
    ):
        raise llm.LLMServiceError(
            "The suggested activity contains invalid details."
        )

    return replacement.model_copy(
        update={
            "category": selected_activity.category,
            "estimated_cost": round(replacement.estimated_cost, 2),
            "latitude": None,
            "longitude": None,
        }
    )