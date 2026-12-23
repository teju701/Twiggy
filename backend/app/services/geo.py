import math

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.96801, 77.5871),
    "bangalore": (12.96801, 77.5871),
    "chennai": (13.06893, 80.27467),
    "delhi": (28.62248, 77.21457),
    "hyderabad": (17.38923, 78.48036),
    "mumbai": (19.05897, 72.87822),
    "pune": (18.51159, 73.87447),
}

DEFAULT_CITY = "Bengaluru"


def normalize_city(city: str) -> str:
    """Return canonical city name for known cities, else stripped input."""
    cleaned = city.strip()
    key = cleaned.lower()
    if key == "bangalore":
        return "Bengaluru"
    for known in ("Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"):
        if known.lower() == key:
            return known
    return cleaned or DEFAULT_CITY


def city_center(city: str) -> tuple[float, float]:
    """Return (lat, lng) for a city centre, falling back to Bengaluru."""
    return CITY_CENTERS.get(city.strip().lower(), CITY_CENTERS["bengaluru"])


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two coordinates."""
    earth_radius_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * earth_radius_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_eta_minutes(
    prep_minutes: int,
    user_lat: float,
    user_lng: float,
    rest_lat: float,
    rest_lng: float,
    speed_kmph: float = 24.0,
) -> int:
    """Calculate delivery ETA = prep_minutes + travel time rounded up."""
    distance_km = haversine_km(user_lat, user_lng, rest_lat, rest_lng)
    travel_minutes = math.ceil((distance_km / max(speed_kmph, 1.0)) * 60.0)
    return prep_minutes + travel_minutes
