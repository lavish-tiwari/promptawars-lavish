"""Open-Meteo weather polling with DB caching and stale-data fallback."""

from datetime import datetime, timedelta, timezone
from typing import Tuple

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import SimulationState, WeatherSnapshot

WMO_CODE_LABELS = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
}


def poll_open_meteo_weather(db: Session, force_refresh: bool = False) -> Tuple[WeatherSnapshot, bool]:
    """Fetch current Hyderabad weather from Open-Meteo or return cached snapshot.

    Returns (WeatherSnapshot, used_live_api).
    If Open-Meteo is unreachable, marks latest snapshot is_stale=True and
    updates SimulationState.weather_stale=True.
    """
    settings = get_settings()
    now = datetime.now(timezone.utc)

    latest = (
        db.query(WeatherSnapshot)
        .order_by(WeatherSnapshot.fetched_at.desc(), WeatherSnapshot.id.desc())
        .first()
    )
    sim = db.get(SimulationState, 1)

    if not force_refresh and latest is not None and not latest.is_simulated:
        fetched = latest.fetched_at
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        age = now - fetched
        if age < timedelta(seconds=settings.weather_poll_interval_seconds):
            return latest, False

    params = {
        "latitude": settings.hyderabad_lat,
        "longitude": settings.hyderabad_lon,
        "current": "temperature_2m,precipitation,rain,wind_speed_10m,weather_code",
        "precipitation_unit": "mm",
    }

    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.get(settings.open_meteo_base_url, params=params)
            resp.raise_for_status()
            data = resp.json()

        current = data.get("current", {})
        wcode = int(current.get("weather_code", 0))
        snap = WeatherSnapshot(
            location_name="Hyderabad, IN (Open-Meteo Live)",
            lat=float(data.get("latitude", settings.hyderabad_lat)),
            lon=float(data.get("longitude", settings.hyderabad_lon)),
            temperature_c=float(current.get("temperature_2m", 27.0)),
            precipitation_mm=float(current.get("precipitation", 0.0)),
            rain_mm=float(current.get("rain", 0.0)),
            wind_speed_kmh=float(current.get("wind_speed_10m", 0.0)),
            weather_code=wcode,
            condition_label=WMO_CODE_LABELS.get(wcode, f"Weather code {wcode}"),
            source="open_meteo",
            is_stale=False,
            is_simulated=False,
            fetched_at=now,
        )
        db.add(snap)
        if sim is not None:
            sim.weather_stale = False
            sim.last_weather_poll = now
        db.flush()
        return snap, True
    except Exception:
        # Downtime fallback: serve cached weather with explicit stale flag
        if latest is not None:
            latest.is_stale = True
            if latest.source == "open_meteo":
                latest.source = "cached_fallback"
            if sim is not None:
                sim.weather_stale = True
            db.flush()
            return latest, False

        fallback = WeatherSnapshot(
            location_name="Hyderabad, IN (Offline Cached Baseline)",
            lat=settings.hyderabad_lat,
            lon=settings.hyderabad_lon,
            temperature_c=26.5,
            precipitation_mm=12.0,
            rain_mm=12.0,
            wind_speed_kmh=16.0,
            weather_code=63,
            condition_label="Moderate rain (offline fallback)",
            source="cached_fallback",
            is_stale=True,
            is_simulated=True,
            fetched_at=now,
        )
        db.add(fallback)
        if sim is not None:
            sim.weather_stale = True
        db.flush()
        return fallback, False
