"""B3: Retrieve destination photos from the Unsplash API.

Follows the Unsplash API guidelines: the image is shown straight from the URL
the API returns, the photographer and Unsplash are credited with links, and a
download is counted once, when a photo is first picked for a destination.
"""

import logging

import httpx

from app.config import settings

logger = logging.getLogger("wanderwise")

UNSPLASH_SEARCH_URL = "https://api.unsplash.com/search/photos"
UNSPLASH_API_ORIGIN = "https://api.unsplash.com/"
UTM = "utm_source=wanderwise&utm_medium=referral"


def _auth_headers() -> dict:
    return {
        "Authorization": f"Client-ID {settings.unsplash_access_key}",
        "Accept-Version": "v1",
    }


def _describe(exc: Exception) -> str:
    """Error type, plus the status code for HTTP errors. Never the key or the request."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{type(exc).__name__} {exc.response.status_code}"
    return type(exc).__name__


def _with_utm(url) -> str | None:
    """Return the profile link as https with our UTM added, or None if it isn't a web link."""
    if not isinstance(url, str):
        return None
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    if not url.startswith("https://"):
        return None
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{UTM}"


def _track_download(download_location: str | None) -> None:
    """Tell Unsplash the photo was picked. This only counts a download; the response isn't used.

    A failure is logged and ignored, so it never stops the photo from being shown or cached.
    """
    # Only send the key back to Unsplash's own API.
    if not download_location or not download_location.startswith(UNSPLASH_API_ORIGIN):
        return

    try:
        response = httpx.get(download_location, headers=_auth_headers(), timeout=3.0)
        response.raise_for_status()
    except Exception as exc:
        logger.warning("Unsplash download ping failed: %s", _describe(exc))


def search_destination_photo(destination: str) -> dict | None:
    """Return one Unsplash photo or None if unavailable.

    The API key stays on the backend. Database caching is handled
    separately by the photos endpoint, which only calls this on a cache miss.
    """
    destination = destination.strip()

    if not destination or not settings.unsplash_access_key:
        return None

    try:
        response = httpx.get(
            UNSPLASH_SEARCH_URL,
            headers=_auth_headers(),
            params={
                "query": destination,
                "per_page": 1,
                "orientation": "landscape",
                "content_filter": "high",
            },
            timeout=5.0,
        )
        # 401, 403 (rate limit exceeded) and 429 all end up here as errors.
        response.raise_for_status()

        results = response.json().get("results") or []
        if not results:
            return None

        photo = results[0]
        photo_url = (photo.get("urls") or {}).get("regular")

        if not photo_url:
            return None

        user = photo.get("user") or {}
        result = {
            "photo_url": photo_url,
            "photographer": user.get("name") or "Unknown",
            "photographer_url": _with_utm((user.get("links") or {}).get("html")),
        }
        download_location = (photo.get("links") or {}).get("download_location")

    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError) as exc:
        logger.warning(
            "Unsplash photo unavailable for %s: %s",
            destination,
            _describe(exc),
        )
        return None

    _track_download(download_location)
    return result
