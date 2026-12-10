"""Single-place coordinate conversion and geometry helpers.

CONVENTION:
- GeoJSON and OpenRouteService strictly use [lon, lat].
- Leaflet strictly uses [lat, lon].
- All conversions between the two formats MUST happen exclusively through this module.
"""

import math
from typing import Any, Dict, List, Sequence, Tuple

LonLat = Tuple[float, float]
LatLon = Tuple[float, float]


def lon_lat_to_lat_lon(coord: Sequence[float]) -> List[float]:
    """Convert a single [lon, lat] coordinate to Leaflet [lat, lon]."""
    if len(coord) < 2:
        raise ValueError(f"Expected coordinate with at least 2 elements, got {coord!r}")
    lon, lat = float(coord[0]), float(coord[1])
    return [lat, lon]


def lat_lon_to_lon_lat(coord: Sequence[float]) -> List[float]:
    """Convert a single Leaflet [lat, lon] coordinate to GeoJSON/ORS [lon, lat]."""
    if len(coord) < 2:
        raise ValueError(f"Expected coordinate with at least 2 elements, got {coord!r}")
    lat, lon = float(coord[0]), float(coord[1])
    return [lon, lat]


def geojson_linestring_to_leaflet(geojson: Dict[str, Any]) -> List[List[float]]:
    """Convert a GeoJSON LineString ([lon, lat]) into Leaflet polyline points ([lat, lon])."""
    if geojson.get("type") != "LineString":
        raise ValueError(f"Expected GeoJSON LineString, got {geojson.get('type')!r}")
    coords = geojson.get("coordinates", [])
    return [lon_lat_to_lat_lon(pt) for pt in coords]


def geojson_polygon_to_leaflet(geojson: Dict[str, Any]) -> List[List[List[float]]]:
    """Convert a GeoJSON Polygon ([lon, lat]) into Leaflet polygon rings ([lat, lon])."""
    if geojson.get("type") != "Polygon":
        raise ValueError(f"Expected GeoJSON Polygon, got {geojson.get('type')!r}")
    rings = geojson.get("coordinates", [])
    return [[lon_lat_to_lat_lon(pt) for pt in ring] for ring in rings]


def make_closed_geojson_polygon(lon_lat_points: Sequence[Sequence[float]]) -> Dict[str, Any]:
    """Build a valid, closed RFC 7946 GeoJSON Polygon from [lon, lat] vertices."""
    if len(lon_lat_points) < 3:
        raise ValueError("A GeoJSON Polygon ring requires at least 3 distinct points.")
    ring = [[float(pt[0]), float(pt[1])] for pt in lon_lat_points]
    if ring[0] != ring[-1]:
        ring.append(list(ring[0]))
    return {"type": "Polygon", "coordinates": [ring]}


def make_bbox_polygon(center_lat: float, center_lon: float, radius_m: float) -> Dict[str, Any]:
    """Create a rectangular/octagonal GeoJSON Polygon ([lon, lat]) around a center point."""
    lat_deg = radius_m / 111_320.0
    lon_deg = radius_m / (111_320.0 * max(math.cos(math.radians(center_lat)), 0.1))
    # 8-vertex octagon in [lon, lat] order for smoother ORS avoid_polygons handling
    vertices: List[List[float]] = []
    for idx in range(8):
        angle = 2.0 * math.pi * idx / 8.0
        v_lon = round(center_lon + lon_deg * math.cos(angle), 6)
        v_lat = round(center_lat + lat_deg * math.sin(angle), 6)
        vertices.append([v_lon, v_lat])
    return make_closed_geojson_polygon(vertices)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two (lat, lon) coordinates."""
    r_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def point_in_geojson_polygon(lon: float, lat: float, polygon_geojson: Dict[str, Any]) -> bool:
    """Ray-casting point-in-polygon check for GeoJSON Polygon ([lon, lat])."""
    if polygon_geojson.get("type") != "Polygon":
        return False
    rings = polygon_geojson.get("coordinates", [])
    if not rings:
        return False
    outer = rings[0]
    inside = _point_in_ring(lon, lat, outer)
    if not inside:
        return False
    for hole in rings[1:]:
        if _point_in_ring(lon, lat, hole):
            return False
    return True


def _point_in_ring(x: float, y: float, ring: Sequence[Sequence[float]]) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        intersects = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _segments_intersect(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    q1: Tuple[float, float],
    q2: Tuple[float, float],
) -> bool:
    """Return True if line segments p1-p2 and q1-q2 intersect."""
    def ccw(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> float:
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])

    d1 = ccw(q1, q2, p1)
    d2 = ccw(q1, q2, p2)
    d3 = ccw(p1, p2, q1)
    d4 = ccw(p1, p2, q2)

    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and (
        (d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)
    ):
        return True

    def on_segment(a: Tuple[float, float], b: Tuple[float, float], p: Tuple[float, float]) -> bool:
        return (
            min(a[0], b[0]) - 1e-12 <= p[0] <= max(a[0], b[0]) + 1e-12
            and min(a[1], b[1]) - 1e-12 <= p[1] <= max(a[1], b[1]) + 1e-12
        )

    if abs(d1) < 1e-12 and on_segment(q1, q2, p1):
        return True
    if abs(d2) < 1e-12 and on_segment(q1, q2, p2):
        return True
    if abs(d3) < 1e-12 and on_segment(p1, p2, q1):
        return True
    if abs(d4) < 1e-12 and on_segment(p1, p2, q2):
        return True
    return False


def linestring_intersects_polygon(
    linestring_geojson: Dict[str, Any],
    polygon_geojson: Dict[str, Any],
) -> bool:
    """Return True if a GeoJSON LineString ([lon, lat]) enters or crosses a GeoJSON Polygon."""
    if linestring_geojson.get("type") != "LineString" or polygon_geojson.get("type") != "Polygon":
        return False
    pts = [(float(c[0]), float(c[1])) for c in linestring_geojson.get("coordinates", [])]
    rings = polygon_geojson.get("coordinates", [])
    if len(pts) < 2 or not rings or len(rings[0]) < 3:
        return False

    for lon, lat in pts:
        if point_in_geojson_polygon(lon, lat, polygon_geojson):
            return True

    outer = [(float(c[0]), float(c[1])) for c in rings[0]]
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        for j in range(len(outer) - 1):
            c, d = outer[j], outer[j + 1]
            if _segments_intersect(a, b, c, d):
                return True
    return False
