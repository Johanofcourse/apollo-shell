"""
Tests for fetch_teco_outages.lookup_county()'s cache, added 2026-12-21
after a real ~50-minute poll-cycle stall: geo.fcc.gov got slow, and
every incident - across every utility's fetch module, since they all
share this one function - was being re-looked-up fresh every cycle
with no caching at all, even for incidents that had already resolved
successfully hours earlier.
"""

import requests

import fetch_teco_outages as teco


class _FakeResponse:
    def __init__(self, json_data, status_code=200):
        self._json_data = json_data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} error")

    def json(self):
        return self._json_data


class TestLookupCountyCache:
    def setup_method(self):
        teco._county_cache.clear()

    def test_none_coordinates_short_circuit_without_touching_the_cache(self):
        assert teco.lookup_county(None, None) is None
        assert teco._county_cache == {}

    def test_a_successful_lookup_is_served_from_cache_next_time(self, monkeypatch):
        calls = []

        def fake_get(url, timeout=None):
            calls.append(url)
            return _FakeResponse({"results": [{"county_name": "Hillsborough County"}]})

        monkeypatch.setattr(requests, "get", fake_get)

        first = teco.lookup_county(27.9, -82.4)
        second = teco.lookup_county(27.9, -82.4)

        assert first == "Hillsborough"
        assert second == "Hillsborough"
        assert len(calls) == 1

    def test_a_coordinate_with_no_results_is_cached_as_none_too(self, monkeypatch):
        calls = []

        def fake_get(url, timeout=None):
            calls.append(url)
            return _FakeResponse({"results": []})

        monkeypatch.setattr(requests, "get", fake_get)

        assert teco.lookup_county(25.0, -80.0) is None
        assert teco.lookup_county(25.0, -80.0) is None
        assert len(calls) == 1

    def test_a_real_failure_is_never_cached_so_its_retried_next_cycle(self, monkeypatch):
        calls = []

        def fake_get(url, timeout=None):
            calls.append(url)
            raise requests.exceptions.ConnectTimeout("timed out")

        monkeypatch.setattr(requests, "get", fake_get)

        assert teco.lookup_county(28.0, -82.5) is None
        assert teco.lookup_county(28.0, -82.5) is None

        assert len(calls) == 2

    def test_different_coordinates_get_their_own_cache_entries(self, monkeypatch):
        by_coord = {
            (27.9, -82.4): "Hillsborough",
            (25.7, -80.2): "Miami-Dade",
        }

        def fake_get(url, timeout=None):
            for (lat, lon), county in by_coord.items():
                if f"lat={lat}" in url and f"lon={lon}" in url:
                    return _FakeResponse({"results": [{"county_name": f"{county} County"}]})
            raise AssertionError(f"unexpected url: {url}")

        monkeypatch.setattr(requests, "get", fake_get)

        assert teco.lookup_county(27.9, -82.4) == "Hillsborough"
        assert teco.lookup_county(25.7, -80.2) == "Miami-Dade"
        assert len(teco._county_cache) == 2
