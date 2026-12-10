"""Unit tests for single-place coordinate conversions and geometry helpers."""

import pytest

from app.utils.geo import (
    geojson_linestring_to_leaflet,
    geojson_polygon_to_leaflet,
    haversine_km,
    lat_lon_to_lon_lat,
    linestring_intersects_polygon,
    lon_lat_to_lat_lon,
    make_bbox_polygon,
    make_closed_geojson_polygon,
    point_in_geojson_polygon,
)


def test_single_coord_roundtrip():
    # GeoJSON / ORS uses [lon, lat]; Leaflet uses [lat, lon]
    ors_coord = [78.4867, 17.3850]
    leaflet_coord = lon_lat_to_lat_lon(ors_coord)
    assert leaflet_coord == [17.3850, 78.4867]
    assert lat_lon_to_lon_lat(leaflet_coord) == ors_coord


def test_invalid_coord_raises():
    with pytest.raises(ValueError):
        lon_lat_to_lat_lon([78.48])
    with pytest.raises(ValueError):
        lat_lon_to_lon_lat([17.38])


def test_geojson_linestring_to_leaflet():
    line = {
        "type": "LineString",
        "coordinates": [[78.4565, 17.4370], [78.4738, 17.3723]],
    }
    leaflet_pts = geojson_linestring_to_leaflet(line)
    assert leaflet_pts == [[17.4370, 78.4565], [17.3723, 78.4738]]


def test_geojson_polygon_closure_and_leaflet_conversion():
    poly = make_closed_geojson_polygon(
        [[78.47, 17.37], [78.48, 17.37], [78.48, 17.38], [78.47, 17.38]]
    )
    ring = poly["coordinates"][0]
    assert ring[0] == ring[-1]
    assert len(ring) == 5

    leaflet_rings = geojson_polygon_to_leaflet(poly)
    assert leaflet_rings[0][0] == [17.37, 78.47]
    assert leaflet_rings[0][-1] == [17.37, 78.47]


def test_bbox_polygon_and_intersection_checks():
    # Flood polygon around Musi Chaderghat
    hazard = make_bbox_polygon(17.3765, 78.5035, 500.0)
    assert hazard["type"] == "Polygon"
    assert point_in_geojson_polygon(78.5035, 17.3765, hazard) is True
    assert point_in_geojson_polygon(78.4565, 17.4370, hazard) is False

    # Line crossing straight through the hazard center
    crossing_line = {
        "type": "LineString",
        "coordinates": [[78.4900, 17.3765], [78.5200, 17.3765]],
    }
    assert linestring_intersects_polygon(crossing_line, hazard) is True

    # Detour line completely north of the hazard
    safe_line = {
        "type": "LineString",
        "coordinates": [[78.4900, 17.4100], [78.5200, 17.4100]],
    }
    assert linestring_intersects_polygon(safe_line, hazard) is False


def test_haversine_hyderabad_distance():
    # Begumpet (17.4370, 78.4565) to Osmania Hospital (17.3723, 78.4738) ~ 7.4 km
    dist = haversine_km(17.4370, 78.4565, 17.3723, 78.4738)
    assert 6.5 <= dist <= 8.5
