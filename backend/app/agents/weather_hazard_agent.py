"""1. Weather and Hazard Agent: polls Open-Meteo and maintains estimated/injected hazard zones."""

import uuid
from datetime import datetime, timezone
from typing import List

from sqlalchemy.orm import Session

from app.db.models import HazardZone
from app.schemas.agents import WeatherHazardInput, WeatherHazardOutput
from app.schemas.common import AgentName, HazardSource, SeverityLevel
from app.services.audit import record_agent_log
from app.services.weather import poll_open_meteo_weather
from app.utils.geo import make_bbox_polygon


class WeatherHazardAgent:
    """Polls weather telemetry and maintains active hazard polygons."""

    name = AgentName.WEATHER_HAZARD.value

    def run(self, db: Session, payload: WeatherHazardInput) -> WeatherHazardOutput:
        now = datetime.now(timezone.utc)
        snap, used_live = poll_open_meteo_weather(db, force_refresh=payload.force_refresh)

        newly_created_id = None
        if (
            payload.inject_hazard_lat is not None
            and payload.inject_hazard_lon is not None
            and payload.inject_severity is not None
        ):
            haz_id = f"haz-{uuid.uuid4().hex[:8]}"
            poly = make_bbox_polygon(
                payload.inject_hazard_lat,
                payload.inject_hazard_lon,
                payload.inject_radius_m,
            )
            haz = HazardZone(
                id=haz_id,
                name=payload.inject_name or f"Injected Flood Zone ({payload.inject_severity.value.upper()})",
                severity=payload.inject_severity.value,
                reason=payload.inject_reason
                or "Simulated flash-flood blockage injected into Hyderabad operational corridor.",
                source=HazardSource.INJECTED_SCENARIO.value,
                is_estimated=True,
                is_simulated=True,
                active=True,
                polygon_geojson=poly,
                center_lat=payload.inject_hazard_lat,
                center_lon=payload.inject_hazard_lon,
                radius_m=payload.inject_radius_m,
                created_at=now,
            )
            db.add(haz)
            db.flush()
            newly_created_id = haz_id

        active_hazards: List[HazardZone] = (
            db.query(HazardZone).filter(HazardZone.active.is_(True)).all()
        )
        high_cnt = sum(1 for h in active_hazards if h.severity == SeverityLevel.HIGH.value)
        med_cnt = sum(1 for h in active_hazards if h.severity == SeverityLevel.MEDIUM.value)

        reason = (
            f"Injected {payload.inject_severity.value} flood hazard {newly_created_id}."
            if newly_created_id
            else f"Weather sync ({'Open-Meteo live' if used_live else 'cached/stale'}): "
            f"{snap.precipitation_mm} mm precip, {len(active_hazards)} active hazard zones."
        )

        out = WeatherHazardOutput(
            precipitation_mm=snap.precipitation_mm,
            condition_label=snap.condition_label,
            weather_stale=snap.is_stale,
            active_hazard_ids=[h.id for h in active_hazards],
            high_severity_count=high_cnt,
            medium_severity_count=med_cnt,
            newly_created_hazard_id=newly_created_id,
            reason=reason,
        )

        record_agent_log(
            db,
            agent_name=self.name,
            action="inject_hazard" if newly_created_id else "poll_weather_and_hazards",
            input_data=payload.model_dump(mode="json"),
            output_data=out.model_dump(mode="json"),
            reason=reason,
        )
        return out
