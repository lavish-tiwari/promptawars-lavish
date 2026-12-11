"""2. Demand Agent: parses requests (LLM + fallback), checks duplicates, scores priority deterministically."""

import hashlib
from typing import Dict, Optional

from sqlalchemy.orm import Session

from app.db.models import ReliefOrder, ReliefSite
from app.schemas.agents import DemandInput, DemandOutput
from app.schemas.common import AgentName, OrderStatus, SupplyType
from app.services.audit import record_agent_log
from app.services.llm_client import GeminiAssistant
from app.services.priority import compute_priority_score


class DemandAgent:
    """Turns incoming requests into structured relief orders with deterministic priority."""

    name = AgentName.DEMAND.value

    def __init__(self, llm: Optional[GeminiAssistant] = None) -> None:
        self.llm = llm or GeminiAssistant()

    def _resolve_site(self, db: Session, site_id: Optional[str], site_hint: Optional[str]) -> ReliefSite:
        if site_id:
            site = db.get(ReliefSite, site_id)
            if site is not None:
                return site

        sites = db.query(ReliefSite).order_by(ReliefSite.id).all()
        if site_hint:
            hint_l = site_hint.lower()
            for s in sites:
                if hint_l in s.name.lower() or hint_l in s.area.lower():
                    return s
        # Default to Chaderghat Musi Relief Camp (most flood-exposed shelter)
        for s in sites:
            if s.id == "site-04":
                return s
        return sites[0]

    @staticmethod
    def compute_request_hash(site_id: str, items: Dict[str, int]) -> str:
        norm = "|".join(f"{k}:{int(v)}" for k, v in sorted(items.items()) if int(v) > 0)
        return hashlib.sha256(f"{site_id}::{norm}".encode("utf-8")).hexdigest()[:24]

    def run(self, db: Session, payload: DemandInput) -> DemandOutput:
        used_llm = False
        is_fallback = False
        site_hint: Optional[str] = None
        items_map: Dict[str, int] = {}

        if payload.raw_text and not payload.items_requested:
            parsed, used_llm, is_fallback = self.llm.parse_relief_request(payload.raw_text)
            site_hint = parsed.site_hint
            items_map = {k.value: max(1, int(v)) for k, v in parsed.items_requested.items() if int(v) > 0}
            urgency = payload.urgency or parsed.urgency
            people = payload.people_affected or parsed.people_affected
            is_med = (
                payload.is_medical_or_rescue
                if payload.is_medical_or_rescue is not None
                else parsed.is_medical_or_rescue
            )
        else:
            valid_types = {s.value for s in SupplyType}
            for k, v in (payload.items_requested or {}).items():
                if k in valid_types and int(v) > 0:
                    items_map[k] = int(v)
            if not items_map:
                items_map = {SupplyType.WATER.value: 20}
            urgency = payload.urgency or 3
            people = payload.people_affected or 20
            is_med = (
                payload.is_medical_or_rescue
                if payload.is_medical_or_rescue is not None
                else (
                    SupplyType.MEDICINE.value in items_map
                    or SupplyType.RESCUE_EQUIPMENT.value in items_map
                )
            )

        site = self._resolve_site(db, payload.site_id, site_hint)
        req_hash = self.compute_request_hash(site.id, items_map)

        # Duplicate check against active non-terminal orders for same site & items
        terminal = {
            OrderStatus.DELIVERED.value,
            OrderStatus.PARTIALLY_DELIVERED.value,
            OrderStatus.CANCELLED.value,
            OrderStatus.FAILED.value,
        }
        dup = (
            db.query(ReliefOrder)
            .filter(
                ReliefOrder.request_hash == req_hash,
                ~ReliefOrder.status.in_(terminal),
            )
            .first()
        )

        score = compute_priority_score(
            urgency=urgency,
            people_affected=people,
            vulnerability=site.vulnerability_score,
            wait_minutes=payload.wait_minutes,
            is_medical_or_rescue=is_med,
        )

        if dup is not None:
            reason = f"Detected duplicate active request matching {dup.id} ({site.name})."
        else:
            reason = (
                f"Structured order for {site.name}: items={items_map}, urgency={urgency}, "
                f"people={people}, priority={score}."
            )

        out = DemandOutput(
            is_duplicate=(dup is not None),
            duplicate_order_id=dup.id if dup else None,
            site_id=site.id,
            items_requested=items_map,
            urgency=urgency,
            people_affected=people,
            vulnerability=site.vulnerability_score,
            priority_score=score,
            is_medical_or_rescue=is_med,
            used_llm=used_llm,
            is_fallback=is_fallback,
            reason=reason,
        )

        record_agent_log(
            db,
            agent_name=self.name,
            action="parse_and_prioritise",
            input_data=payload.model_dump(mode="json"),
            output_data=out.model_dump(mode="json"),
            reason=reason,
            used_llm=used_llm,
            is_fallback=is_fallback,
        )
        return out
