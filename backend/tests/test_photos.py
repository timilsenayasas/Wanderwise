"""B3: Tests for destination photos and Unsplash caching.

Every test swaps in a fake httpx.get, so nothing here reaches Unsplash.
"""

import httpx

from app.config import settings
from app.services import unsplash

PHOTO_URL = "https://images.unsplash.com/photo-test?ixid=abc123&w=1080"
PROFILE_URL = "https://unsplash.com/@testphotographer"
DOWNLOAD_URL = "https://api.unsplash.com/photos/test-id/download?ixid=abc123"
UTM = "utm_source=wanderwise&utm_medium=referral"

NULL_PHOTO = {"photo_url": None, "photographer": None, "photographer_url": None}


def unsplash_result():
    return {
        "urls": {"regular": PHOTO_URL},
        "user": {"name": "Test Photographer", "links": {"html": PROFILE_URL}},
        "links": {"download_location": DOWNLOAD_URL},
    }


class FakeUnsplash:
    """Stands in for httpx.get and records every call."""

    def __init__(self, results=None, search_status=200, ping_fails=False, search_error=None):
        self.results = [unsplash_result()] if results is None else results
        self.search_status = search_status
        self.ping_fails = ping_fails
        self.search_error = search_error
        self.calls = []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        request = httpx.Request("GET", url)

        if url == unsplash.UNSPLASH_SEARCH_URL:
            if self.search_error:
                raise self.search_error
            return httpx.Response(
                self.search_status, json={"results": self.results}, request=request
            )

        if url == DOWNLOAD_URL:
            if self.ping_fails:
                raise httpx.ConnectError("Simulated ping failure")
            return httpx.Response(200, json={"url": PHOTO_URL}, request=request)

        raise AssertionError(f"Unexpected request to {url}")

    def urls(self):
        return [url for url, _ in self.calls]


def use_fake(monkeypatch, fake):
    monkeypatch.setattr(settings, "unsplash_access_key", "test-key")
    monkeypatch.setattr(unsplash.httpx, "get", fake)
    return fake


def test_missing_key_returns_null_without_a_request(client, monkeypatch):
    fake = FakeUnsplash()
    monkeypatch.setattr(unsplash.httpx, "get", fake)
    monkeypatch.setattr(settings, "unsplash_access_key", "")

    response = client.get("/api/photos", params={"query": "Chicago"})

    assert response.status_code == 200
    assert response.json() == NULL_PHOTO
    assert fake.calls == []


def test_first_request_searches_and_pings_then_cache_is_used(client, monkeypatch):
    fake = use_fake(monkeypatch, FakeUnsplash())

    first = client.get("/api/photos", params={"query": "Chicago"})

    assert first.status_code == 200
    assert fake.urls() == [unsplash.UNSPLASH_SEARCH_URL, DOWNLOAD_URL]

    search_kwargs = fake.calls[0][1]
    assert search_kwargs["headers"]["Authorization"] == "Client-ID test-key"
    assert search_kwargs["headers"]["Accept-Version"] == "v1"
    assert search_kwargs["params"] == {
        "query": "chicago",
        "per_page": 1,
        "orientation": "landscape",
        "content_filter": "high",
    }
    assert fake.calls[1][1]["headers"]["Authorization"] == "Client-ID test-key"

    second = client.get("/api/photos", params={"query": " CHICAGO "})

    assert second.status_code == 200
    assert second.json() == first.json()
    assert len(fake.calls) == 2


def test_photo_url_unchanged_and_profile_link_has_utm(client, monkeypatch):
    use_fake(monkeypatch, FakeUnsplash())

    body = client.get("/api/photos", params={"query": "Kathmandu"}).json()

    assert body["photo_url"] == PHOTO_URL
    assert body["photographer"] == "Test Photographer"
    assert body["photographer_url"] == f"{PROFILE_URL}?{UTM}"


def test_no_results_returns_null(client, monkeypatch):
    fake = use_fake(monkeypatch, FakeUnsplash(results=[]))

    response = client.get("/api/photos", params={"query": "Unknown Place"})

    assert response.status_code == 200
    assert response.json() == NULL_PHOTO
    assert fake.urls() == [unsplash.UNSPLASH_SEARCH_URL]


def test_connection_error_returns_null(client, monkeypatch):
    use_fake(
        monkeypatch,
        FakeUnsplash(search_error=httpx.ConnectError("Simulated connection failure")),
    )

    response = client.get("/api/photos", params={"query": "Dallas"})

    assert response.status_code == 200
    assert response.json() == NULL_PHOTO


def test_rate_limit_returns_null_and_is_not_cached(client, monkeypatch):
    fake = use_fake(monkeypatch, FakeUnsplash(search_status=403))

    limited = client.get("/api/photos", params={"query": "Lisbon"})

    assert limited.status_code == 200
    assert limited.json() == NULL_PHOTO
    assert fake.urls() == [unsplash.UNSPLASH_SEARCH_URL]

    # Once the limit resets, the next request searches again and gets the photo.
    fake.search_status = 200
    retry = client.get("/api/photos", params={"query": "Lisbon"})

    assert retry.json()["photo_url"] == PHOTO_URL
    assert fake.urls() == [
        unsplash.UNSPLASH_SEARCH_URL,
        unsplash.UNSPLASH_SEARCH_URL,
        DOWNLOAD_URL,
    ]


def test_failed_download_ping_still_returns_and_caches_photo(client, monkeypatch):
    fake = use_fake(monkeypatch, FakeUnsplash(ping_fails=True))

    first = client.get("/api/photos", params={"query": "Pokhara"})

    assert first.status_code == 200
    assert first.json()["photo_url"] == PHOTO_URL
    assert fake.urls() == [unsplash.UNSPLASH_SEARCH_URL, DOWNLOAD_URL]

    second = client.get("/api/photos", params={"query": "Pokhara"})

    assert second.json() == first.json()
    assert len(fake.calls) == 2
