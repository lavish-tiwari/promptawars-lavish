"""OpenRouteService Directions v2 client, route caching, hazard-avoiding fallback, and safety verifier."""

import hashlib
import json
import math
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import HazardZone, RouteCache, SimulationState
from app.schemas.agents import RoutingInput, RoutingOutput
from app.schemas.common import SeverityLevel
from app.utils.geo import (
    haversine_km,
    linestring_intersects_polygon,
    point_in_geojson_polygon,
)

_LAST_ORS_CALL_MONOTONIC: float = 0.0


def _avoid_signature(hazards: Sequence[HazardZone]) -> str:
    payload = sorted(f"{h.id}:{h.severity}:{round(h.center_lat,4)},{round(h.center_lon,4)}" for h in hazards)
    return hashlib.sha256("|".join(payload).encode("utf-8")).hexdigest()[:24]


def _route_cache_key(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    avoid_sig: str,
) -> str:
    raw = f"{origin_lat:.5f},{origin_lon:.5f}->{dest_lat:.5f},{dest_lon:.5f}|{avoid_sig}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _build_avoid_polygons_geojson(hazards: Sequence[HazardZone]) -> Optional[Dict[str, Any]]:
    """Build valid GeoJSON Polygon or MultiPolygon ([lon, lat]) for ORS options.avoid_polygons."""
    polys = [h.polygon_geojson for h in hazards if h.polygon_geojson and h.polygon_geojson.get("type") == "Polygon"]
    if not polys:
        return None
    if len(polys) == 1:
        return polys[0]
    return {
        "type": "MultiPolygon",
        "coordinates": [p["coordinates"] for p in polys],
    }


def _line_distance_km(coords_lon_lat: Sequence[Sequence[float]]) -> float:
    total = 0.0
    for i in range(len(coords_lon_lat) - 1):
        lon1, lat1 = coords_lon_lat[i][0], coords_lon_lat[i][1]
        lon2, lat2 = coords_lon_lat[i + 1][0], coords_lon_lat[i + 1][1]
        total += haversine_km(lat1, lon1, lat2, lon2)
    return round(total, 2)


def verify_route_safety(
    route_geojson: Dict[str, Any],
    active_hazards: Sequence[HazardZone],
) -> Tuple[bool, SeverityLevel, float, List[str]]:
    """Deterministically verify a GeoJSON LineString against all active HazardZones.

    Returns:
        (is_safe_from_high, max_severity_crossed, risk_score, crossed_hazard_ids)
    """
    max_sev = SeverityLevel.NONE
    crossed_ids: List[str] = []
    sev_rank = {
        SeverityLevel.NONE: 0,
        SeverityLevel.LOW: 1,
        SeverityLevel.MEDIUM: 2,
        SeverityLevel.HIGH: 3,
    }

    for hazard in active_hazards:
        if not hazard.active:
            continue
        if linestring_intersects_polygon(route_geojson, hazard.polygon_geojson):
            crossed_ids.append(hazard.id)
            h_sev = SeverityLevel(hazard.severity)
            if sev_rank[h_sev] > sev_rank[max_sev]:
                max_sev = h_sev

    is_safe_from_high = max_sev != SeverityLevel.HIGH
    risk_by_sev = {
        SeverityLevel.NONE: 0.08,
        SeverityLevel.LOW: 0.28,
        SeverityLevel.MEDIUM: 0.62,
        SeverityLevel.HIGH: 1.0,
    }
    return is_safe_from_high, max_sev, risk_by_sev[max_sev], crossed_ids


def _local_hazard_avoiding_route(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    avoid_hazards: Sequence[HazardZone],
) -> Optional[Dict[str, Any]]:
    """Compute a deterministic safe corridor LineString ([lon, lat]) avoiding hazard polygons.

    Used only when OpenRouteService is unconfigured, offline, or rate-limited.
    Returns None if no clean geometric detour can avoid the given polygons.
    """
    # If origin or destination lies inside an avoided polygon, no safe path exists
    for haz in avoid_hazards:
        if point_in_geojson_polygon(origin_lon, origin_lat, haz.polygon_geojson):
            return None
        if point_in_geojson_polygon(dest_lon, dest_lat, haz.polygon_geojson):
            return None

    direct = {
        "type": "LineString",
        "coordinates": [
            [round(origin_lon, 6), round(origin_lat, 6)],
            [round((origin_lon + dest_lon) / 2.0, 6), round((origin_lat + dest_lat) / 2.0, 6)],
            [round(dest_lon, 6), round(dest_lat, 6)],
        ],
    }

    blocking = [h for h in avoid_hazards if linestring_intersects_polygon(direct, h.polygon_geojson)]
    if not blocking:
        return direct

    # Try perpendicular/angled detours around the centroid of blocking hazards
    avg_lat = sum(h.center_lat for h in blocking) / len(blocking)
    avg_lon = sum(h.center_lon for h in blocking) / len(blocking)
    max_radius_m = max(h.radius_m for h in blocking)

    d_lat = dest_lat - origin_lat
    d_lon = dest_lon - origin_lon
    norm = math.hypot(d_lat, d_lon) or 1e-6
    perp_lat = -d_lon / norm
    perp_lon = d_lat / norm

    # Try both sides of the hazard cluster at increasing clearance multiples
    for mult in (1.5, 2.2, 3.2, 4.5):
        offset_lat_deg = (max_radius_m * mult) / 111_320.0
        offset_lon_deg = (max_radius_m * mult) / (111_320.0 * max(math.cos(math.radians(avg_lat)), 0.1))
        for sign in (1.0, -1.0):
            wp1_lon = round(avg_lon + sign * perp_lon * offset_lon_deg * 1.15 - (d_lon / norm) * offset_lon_deg * 0.4, 6)
            wp1_lat = round(avg_lat + sign * perp_lat * offset_lat_deg * 1.15 - (d_lat / norm) * offset_lat_deg * 0.4, 6)
            wp2_lon = round(avg_lon + sign * perp_lon * offset_lon_deg * 1.15 + (d_lon / norm) * offset_lon_deg * 0.4, 6)
            wp2_lat = round(avg_lat + sign * perp_lat * offset_lat_deg * 1.15 + (d_lat / norm) * offset_lat_deg * 0.4, 6)

            candidate = {
                "type": "LineString",
                "coordinates": [
                    [round(origin_lon, 6), round(origin_lat, 6)],
                    [wp1_lon, wp1_lat],
                    [wp2_lon, wp2_lat],
                    [round(dest_lon, 6), round(dest_lat, 6)],
                ],
            }
            if not any(linestring_intersects_polygon(candidate, h.polygon_geojson) for h in avoid_hazards):
                return candidate

    return None


def compute_safe_route(db: Session, req: RoutingInput) -> RoutingOutput:
    """Compute a hazard-avoiding route via ORS (cached & rate-limited) or safe fallback.

    Enforces the absolute safety rule: NEVER return a route crossing a high-severity hazard.
    """
    global _LAST_ORS_CALL_MONOTONIC
    settings = get_settings()
    now = datetime.now(timezone.utc)
    sim = db.get(SimulationState, 1)

    all_active_hazards = db.query(HazardZone).filter(HazardZone.active.is_(True)).all()
    avoid_set = {s.value for s in req.avoid_severities}
    # Always avoid high severity regardless of caller arguments
    avoid_set.add(SeverityLevel.HIGH.value)
    avoid_hazards = [h for h in all_active_hazards if h.severity in avoid_set]

    # Fast fail if origin or destination is inside a high-severity zone
    for haz in all_active_hazards:
        if haz.severity == SeverityLevel.HIGH.value:
            if point_in_geojson_polygon(req.origin_lon, req.origin_lat, haz.polygon_geojson) or point_in_geojson_polygon(
                req.dest_lon, req.dest_lat, haz.polygon_geojson
            ):
                return RoutingOutput(
                    reachable=False,
                    routing_source="unreachable",
                    avoided_hazard_ids=[haz.id],
                    reason=f"Origin or destination lies inside high-severity hazard '{haz.name}'.",
                )

    avoid_sig = _avoid_signature(avoid_hazards)
    c_key = _route_cache_key(req.origin_lat, req.origin_lon, req.dest_lat, req.dest_lon, avoid_sig)
    cached = db.query(RouteCache).filter(RouteCache.cache_key == c_key).one_or_none()

    route_geojson: Optional[Dict[str, Any]] = None
    distance_km = 0.0
    eta_minutes = 0.0
    source = "local_safe_fallback"
    is_stale = False

    if cached is not None:
        exp = cached.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp > now:
            route_geojson = cached.route_geojson
            distance_km = cached.distance_km
            eta_minutes = cached.eta_minutes
            source = "cached_ors" if cached.source == "openrouteservice" else cached.source

    # Attempt OpenRouteService if cache miss and API key is configured
    if route_geojson is None and settings.has_ors_key:
        elapsed = time.monotonic() - _LAST_ORS_CALL_MONOTONIC
        if elapsed >= settings.ors_min_interval_seconds:
            url = f"{settings.ors_base_url.rstrip('/')}/v2/directions/driving-car/geojson"
            body: Dict[str, Any] = {
                "coordinates": [
                    [req.origin_lon, req.origin_lat],
                    [req.dest_lon, req.dest_lat],
                ]
            }
            avoid_poly = _build_avoid_polygons_geojson(avoid_hazards)
            if avoid_poly is not None:
                body["options"] = {"avoid_polygons": avoid_poly}

            headers = {
                "Authorization": settings.ors_api_key,
                "Content-Type": "application/json",
            }
            try:
                _LAST_ORS_CALL_MONOTONIC = time.monotonic()
                with httpx.Client(timeout=8.0) as client:
                    resp = client.post(url, json=body, headers=headers)
                    resp.raise_for_status()
                    data = resp.json()

                features = data.get("features", [])
                if features:
                    feat = features[0]
                    geom = feat.get("geometry")
                    summary = feat.get("properties", {}).get("summary", {})
                    if geom and geom.get("type") == "LineString":
                        route_geojson = geom
                        distance_km = round(float(summary.get("distance", 0.0)) / 1000.0, 2)
                        eta_minutes = round(float(summary.get("duration", 0.0)) / 60.0, 1)
                        source = "openrouteservice"
                        is_stale = False
                        if sim is not None:
                            sim.routing_stale = False
                            sim.last_ors_call = now
            except Exception:
                is_stale = True
                if sim is not None:
                    sim.routing_stale = True
        else:
            is_stale = True

    # Stale cache fallback if ORS failed/rate-limited
    if route_geojson is None and cached is not None:
        route_geojson = cached.route_geojson
        distance_km = cached.distance_km
        eta_minutes = cached.eta_minutes
        source = "cached_ors"
        is_stale = True
        if sim is not None:
            sim.routing_stale = True

    # Deterministic local hazard-avoiding corridor fallback
    if route_geojson is None:
        local_line = _local_hazard_avoiding_route(
            req.origin_lat,
            req.origin_lon,
            req.dest_lat,
            req.dest_lon,
            avoid_hazards,
        )
        if local_line is not None:
            route_geojson = local_line
            distance_km = round(_line_distance_km(local_line["coordinates"]) * 1.18, 2)
            eta_minutes = round((distance_km / 32.0) * 60.0, 1)
            source = "local_safe_fallback"
            is_stale = True
            if sim is not None and not settings.has_ors_key:
                # Only mark routing_stale if ORS key is missing or failed
                sim.routing_stale = True

    if route_geojson is None:
        return RoutingOutput(
            reachable=False,
            routing_source="unreachable",
            routing_stale=is_stale,
            avoided_hazard_ids=[h.id for h in avoid_hazards],
            reason="No safe route exists avoiding active flood hazard polygons.",
        )

    # Mandatory geometric safety check against all active hazards
    safe_from_high, max_sev, risk_score, crossed_ids = verify_route_safety(route_geojson, all_active_hazards)

    if not safe_from_high:
        return RoutingOutput(
            reachable=False,
            routing_source="unreachable",
            routing_stale=is_stale,
            max_hazard_severity_crossed=SeverityLevel.HIGH,
            route_risk_score=1.0,
            avoided_hazard_ids=[h.id for h in avoid_hazards],
            reason=f"Blocked unsafe route crossing high-severity zone(s): {crossed_ids}.",
        )

    if max_sev == SeverityLevel.MEDIUM and not req.allow_medium_fallback:
        return RoutingOutput(
            reachable=False,
            routing_source="unreachable",
            routing_stale=is_stale,
            max_hazard_severity_crossed=SeverityLevel.MEDIUM,
            route_risk_score=risk_score,
            avoided_hazard_ids=[h.id for h in avoid_hazards],
            reason=f"Route intersects medium-severity hazard(s) {crossed_ids}; approval or bypass required.",
        )

    # Persist/refresh route cache
    expires = now + timedelta(seconds=settings.route_cache_ttl_seconds)
    if cached is None:
        db.add(
            RouteCache(
                cache_key=c_key,
                origin_lon=req.origin_lon,
                origin_lat=req.origin_lat,
                dest_lon=req.dest_lon,
                dest_lat=req.dest_lat,
                avoid_signature=avoid_sig,
                route_geojson=route_geojson,
                distance_km=distance_km,
                eta_minutes=eta_minutes,
                source=source,
                created_at=now,
                expires_at=expires,
            )
        )
    else:
        cached.route_geojson = route_geojson
        cached.distance_km = distance_km
        cached.eta_minutes = eta_minutes
        cached.source = source
        cached.expires_at = expires
    db.flush()

    return RoutingOutput(
        reachable=True,
        distance_km=distance_km,
        eta_minutes=eta_minutes,
        route_risk_score=risk_score,
        max_hazard_severity_crossed=max_sev,
        avoided_hazard_ids=[h.id for h in avoid_hazards],
        route_geojson=route_geojson,
        routing_source=source,
        routing_stale=is_stale,
        requires_medium_approval=(max_sev == SeverityLevel.MEDIUM),
        reason=(
            f"Computed route via {source} ({distance_km} km, {eta_minutes} min, max hazard: {max_sev.value})."
        ),
    )
