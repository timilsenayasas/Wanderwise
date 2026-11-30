
"""Gemini itinerary service (F3): prompt, call, validate, cache."""

import json
import time
from collections import OrderedDict

from google import genai
from google.genai import errors
from pydantic import ValidationError

from app.config import logger, settings
from app.schemas import ItineraryResponse, TripPlanRequest

# First model = the one main used before F6 (works on the live site).
# The backups were the ones that answered when 3.5-flash-lite was busy on Nov 5.
GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-flash-latest",
    "gemini-3.5-flash",
)

# 503 = model busy; 404 = model retired or renamed. Both mean "try the next one".
FALLBACK_STATUS_CODES = (503, 404)

# In-memory cache of generated itineraries, keyed by the exact request.
# Bounded so a long-running server can't grow it forever; cleared on restart.
CACHE_MAX_ENTRIES = 100
itinerary_cache: OrderedDict[str, ItineraryResponse] = OrderedDict()


class LLMServiceError(Exception):
    """Raised when the itinerary service cannot complete a request."""

    def __init__(self, message: str, retry: bool = True):
        super().__init__(message)
        self.message = message
        self.retry = retry


def get_gemini_client():
    """Create the Gemini client only when AI planning is requested."""
    if not settings.llm_api_key:
        raise LLMServiceError(
            "AI planning isn't configured.",
            retry=False,
        )

    return genai.Client(api_key=settings.llm_api_key)


def generate_content_with_fallback(client, **kwargs):
    """Try each Gemini model in order, moving on when one is busy (503) or gone (404)."""

    last_error = None

    for model in GEMINI_MODELS:
        try:
            logger.info("Attempting Gemini model: %s", model)

            response = client.models.generate_content(
                model=model,
                **kwargs,
            )

            logger.info("Gemini model succeeded: %s", model)
            return response

        except errors.APIError as exc:
            if exc.code not in FALLBACK_STATUS_CODES:
                raise

            last_error = exc
            logger.warning(
                "Gemini model %s unavailable (HTTP %s). Trying next model.",
                model,
                exc.code,
            )

    raise LLMServiceError(
        "All AI models are currently busy. Please try again shortly.",
        retry=True,
    ) from last_error


def build_itinerary_prompt(trip: TripPlanRequest) -> str:
    """Build the prompt used to generate a structured trip itinerary."""

    return f"""
You are the itinerary planning service for WanderWise.

Create a realistic day-by-day travel itinerary using the traveler's
constraints below.

TRIP DETAILS
Origin: {trip.origin}
Destination: {trip.destination}
Start date: {trip.start_date.isoformat()}
End date: {trip.end_date.isoformat()}
Number of travelers: {trip.travelers}
Total trip budget (USD): {trip.budget:.2f}
Interests: {", ".join(trip.interests)}
Pace: {trip.pace or "No preference"}
Dietary preferences: {", ".join(trip.dietary_preferences) or "None"}
Accessibility needs: {", ".join(trip.accessibility_needs) or "None"}

REQUIREMENTS
- Cover every date from the start date through the end date.
- Do not create overlapping activities.
- Do not repeat the same sightseeing attraction, landmark, museum, or named activity across different days.
- Each day should feature unique attractions and experiences.
- Repeated meal categories and necessary transportation are allowed, but avoid recommending the same named restaurant unnecessarily.
- If an attraction requires multiple visits, clearly explain why the repeat is necessary.
- Reflect the traveler's interests throughout the itinerary.
- Include at least one meal suggestion per day.
- Give every activity a start time (24-hour HH:MM) and duration.
- Include estimated cost for each activity.
- estimated_cost is the total for all travelers, not per person.
- Include estimated travel time to the next activity.
- Include latitude and longitude coordinates for each activity.
- Coordinates must represent the actual activity location, not just the destination city.
- Latitude must be between -90 and 90.
- Longitude must be between -180 and 180.
- If the exact location cannot be determined confidently, use null for both coordinates.
- Give every day a base_city: the city or town where the traveler sleeps that night (on the
  last day, where they are). Write it like the destination, e.g. "Chitwan, Nepal". If the trip
  stays in one place, use the same base_city every day. Only change base_city when moving
  somewhere far enough to need a different hotel.
- Set in_transit to true for a day whose night is spent travelling (an overnight flight, train
  or bus) so no hotel is needed; then base_city is where the traveler arrives. Otherwise false.
- Keep the total estimated cost within the traveler's budget when reasonably possible.
- All monetary values must be in US dollars (USD).
- Costs are estimates, not guaranteed prices.
- Do not include booking or payment instructions.

Return ONLY valid JSON.
Do not include Markdown, code fences, commentary, or text outside the JSON.

Use exactly this JSON structure:

{{
  "destination": "string",
  "currency": "USD",
  "total_estimated_cost": 0.00,
  "days": [
    {{
      "date": "YYYY-MM-DD",
      "base_city": "string",
      "in_transit": false,
      "activities": [
        {{
          "start_time": "HH:MM",
          "duration_minutes": 0,
          "name": "string",
          "category": "activity, meal, sightseeing, shopping, nightlife, nature, or transportation",
          "location": "string",
          "latitude": null,
          "longitude": null,
          "description": "string",
          "estimated_cost": 0.00,
          "travel_time_to_next_minutes": 0
        }}
      ]
    }}
  ]
}}
""".strip()


def find_duplicate_activities(itinerary: ItineraryResponse) -> list[str]:
    """Find repeated named attractions across different itinerary days."""

    seen = {}
    duplicates = []

    excluded_categories = {"meal", "transportation"}

    for day in itinerary.days:
        for activity in day.activities:
            category = activity.category.strip().lower()

            if category in excluded_categories:
                continue

            name = " ".join(activity.name.casefold().split())
            location = " ".join(activity.location.casefold().split())

            key = (name, location)

            if key in seen and seen[key] != day.date:
                duplicates.append(activity.name)
            else:
                seen[key] = day.date

    return duplicates


def build_cache_key(trip: TripPlanRequest) -> str:
    """Create a consistent cache key from the trip request."""

    return trip.model_dump_json()


def _remember(cache_key: str, itinerary: ItineraryResponse) -> None:
    itinerary_cache[cache_key] = itinerary
    itinerary_cache.move_to_end(cache_key)

    while len(itinerary_cache) > CACHE_MAX_ENTRIES:
        itinerary_cache.popitem(last=False)  # drop the oldest


def generate_itinerary(trip: TripPlanRequest, use_cache: bool = True) -> ItineraryResponse:
    """Generate an itinerary with Gemini and validate the JSON response.

    use_cache=False always asks Gemini (e.g. "Regenerate" wants a different plan).
    If repeated attractions are detected, retry generation once.
    If duplicates remain after the final attempt, log a warning and keep the plan.
    """

    cache_key = build_cache_key(trip)

    if use_cache and cache_key in itinerary_cache:
        logger.info("LLM cache hit")
        itinerary_cache.move_to_end(cache_key)
        return itinerary_cache[cache_key]

    logger.info("LLM cache miss")

    prompt = build_itinerary_prompt(trip)
    max_attempts = 2

    client = get_gemini_client()

    for attempt in range(max_attempts):
        start_time = time.perf_counter()

        try:
            response = generate_content_with_fallback(
                client,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                },
            )

        except errors.ServerError as exc:
            latency = time.perf_counter() - start_time
            logger.warning(f"LLM request failed after {latency:.2f} seconds")
            raise LLMServiceError(
                "The itinerary service is temporarily unavailable. Please retry."
            ) from exc

        except errors.APIError as exc:
            latency = time.perf_counter() - start_time
            logger.warning(f"LLM request failed after {latency:.2f} seconds")
            raise LLMServiceError(
                "The itinerary service could not complete the request. Please retry."
            ) from exc

        except TimeoutError as exc:
            latency = time.perf_counter() - start_time
            logger.warning(f"LLM request timed out after {latency:.2f} seconds")
            raise LLMServiceError(
                "The itinerary request timed out. Please retry."
            ) from exc

        latency = time.perf_counter() - start_time
        logger.info(f"LLM latency: {latency:.2f} seconds")

        if response.usage_metadata:
            usage = response.usage_metadata
            logger.info(f"LLM input tokens: {usage.prompt_token_count}")
            logger.info(f"LLM output tokens: {usage.candidates_token_count}")
            logger.info(f"LLM total tokens: {usage.total_token_count}")

        if not response.text:
            raise LLMServiceError(
                "The itinerary service returned an empty response. Please retry."
            )

        try:
            response_data = json.loads(response.text)
        except json.JSONDecodeError as exc:
            raise LLMServiceError(
                "The itinerary service returned invalid data. Please retry."
            ) from exc

        try:
            itinerary = ItineraryResponse.model_validate(response_data)
        except ValidationError as exc:
            raise LLMServiceError(
                "The itinerary service returned an invalid itinerary. Please retry."
            ) from exc

        duplicates = find_duplicate_activities(itinerary)

        if not duplicates:
            _remember(cache_key, itinerary)
            return itinerary

        logger.warning(
            "Generated itinerary contains repeated activities (attempt %s/%s): %s",
            attempt + 1,
            max_attempts,
            ", ".join(duplicates),
        )

        if attempt < max_attempts - 1:
            prompt = (
                build_itinerary_prompt(trip)
                + "\n\nIMPORTANT: Your previous itinerary repeated these attractions "
                + "across different days: "
                + ", ".join(duplicates)
                + ". Generate a new itinerary with unique attractions on each day. "
                + "Do not repeat these attractions across multiple days."
            )
        else:
            logger.warning(
                "Keeping itinerary with repeated activities after final attempt: %s",
                ", ".join(duplicates),
            )
            _remember(cache_key, itinerary)
            return itinerary