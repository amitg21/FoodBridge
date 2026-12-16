from json import loads
from threading import Lock
from time import monotonic
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.auth_security import AuthError
from app.schemas.geography import GeoPoint, PlaceSearchResult

_lock = Lock()
_next_search = 0.0
_MAX_RESPONSE_BYTES = 64 * 1024
_LIMIT = 6


def search_places(query: str) -> list[PlaceSearchResult]:
    global _next_search
    with _lock:
        now = monotonic()
        if now < _next_search:
            raise AuthError(
                429, "RATE_LIMITED", "Wait before searching again.", retry_after=1
            )
        _next_search = now + 1

    params = urlencode(
        {
            "q": query,
            "limit": _LIMIT,
            "layer": ("locality", "district", "city", "county", "state"),
        },
        doseq=True,
    )
    request = Request(
        f"https://photon.komoot.io/api/?{params}",
        headers={"Accept": "application/json", "User-Agent": "FoodBridge-Showcase/1.0"},
    )
    try:
        with urlopen(request, timeout=3) as response:
            body = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(body) > _MAX_RESPONSE_BYTES:
            raise ValueError("Place-search response exceeded its maximum size")
        return decode_places(loads(body))
    except (OSError, ValueError) as error:
        raise AuthError(
            503, "DEPENDENCY_UNAVAILABLE", "Real-place search is unavailable."
        ) from error


def decode_places(payload: object) -> list[PlaceSearchResult]:
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise ValueError("Unexpected place-search response")

    results = []
    for feature in payload["features"][:_LIMIT]:
        if not isinstance(feature, dict):
            continue
        properties, geometry = feature.get("properties"), feature.get("geometry")
        if not isinstance(properties, dict) or not isinstance(geometry, dict):
            continue
        coordinates = geometry.get("coordinates")
        if (
            geometry.get("type") != "Point"
            or not isinstance(coordinates, list)
            or len(coordinates) != 2
        ):
            continue
        longitude, latitude = coordinates
        if (
            type(latitude) not in {float, int}
            or type(longitude) not in {float, int}
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            continue
        names = dict.fromkeys(
            value.strip()
            for field in ("name", "district", "city", "state", "country")
            if isinstance(value := properties.get(field), str)
            and value.isprintable()
            and value.strip()
        )
        if not names:
            continue
        results.append(
            PlaceSearchResult(
                label=", ".join(names)[:240],
                point=GeoPoint(latitude=latitude, longitude=longitude),
            )
        )
    return results
