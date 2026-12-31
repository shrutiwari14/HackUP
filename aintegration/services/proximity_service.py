import logging
import threading
import time

import requests


LOGGER = logging.getLogger(__name__)
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
CACHE_TTL_SECONDS = 24 * 60 * 60
_cache: dict[tuple[float, float], tuple[float, str | None]] = {}
_cache_lock = threading.Lock()


def nearby_sensitive_feature(latitude: float, longitude: float) -> tuple[bool, str | None]:
    key = (round(latitude, 4), round(longitude, 4))
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(key)
        if cached and cached[0] > now:
            return True, cached[1]
        if cached:
            del _cache[key]

    query = f"""[out:json][timeout:5];
(
  node(around:500,{key[0]},{key[1]})[amenity~"^(school|hospital)$"];
  way(around:500,{key[0]},{key[1]})[amenity~"^(school|hospital)$"];
  relation(around:500,{key[0]},{key[1]})[amenity~"^(school|hospital)$"];
);
out tags center;"""
    try:
        response = requests.post(
            OVERPASS_URL,
            data={"data": query},
            timeout=6,
        )
        response.raise_for_status()
        elements = response.json().get("elements", [])
        feature = next(
            (
                element.get("tags", {}).get("amenity")
                for element in elements
                if element.get("tags", {}).get("amenity") in {"school", "hospital"}
            ),
            None,
        )
    except (requests.RequestException, ValueError, TypeError) as exc:
        LOGGER.warning("OpenStreetMap proximity lookup failed: %s", exc)
        return False, None

    with _cache_lock:
        _cache[key] = (time.monotonic() + CACHE_TTL_SECONDS, feature)
    return True, feature


def clear_proximity_cache() -> None:
    with _cache_lock:
        _cache.clear()
