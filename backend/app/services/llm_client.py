"""Gemini API client (google-genai SDK) with strict Pydantic schemas and deterministic fallbacks.

CORE RULE:
- LLM only parses free-text requests, explains decisions, summarizes situations,
  and proposes options when constraints conflict.
- LLM NEVER performs stock/priority math or writes to the database directly.
- If Gemini fails, times out, or is unconfigured, deterministic fallbacks execute seamlessly.
"""

import re
from typing import Dict, List, Optional, Tuple

from app.config import get_settings
from app.schemas.agents import (
    ConflictOptionsLLM,
    DecisionExplanationLLM,
    ParsedRequestLLM,
)
from app.schemas.common import SupplyType
from app.schemas.domain import ApprovalOption

SITE_KEYWORDS = [
    ("osmania", "Osmania General Hospital"),
    ("gandhi", "Gandhi Hospital"),
    ("nims", "NIMS Hospital"),
    ("punjagutta", "NIMS Hospital"),
    ("chaderghat", "Chaderghat Musi Relief Camp"),
    ("nampally", "Nampally Sarai Transit Shelter"),
    ("charminar", "Charminar Old City Shelter"),
    ("falaknuma", "Falaknuma Community Hall Camp"),
    ("tolichowki", "Tolichowki Low-Lying Relief Camp"),
    ("nadeem", "Tolichowki Low-Lying Relief Camp"),
    ("lb nagar", "LB Nagar Civic Relief Center"),
    ("kukatpally", "Kukatpally Municipal Shelter"),
    ("moosarambagh", "Moosarambagh Bridge Camp"),
    ("amberpet", "Amberpet Flood Relief Camp"),
]


def parse_request_rule_based(raw_text: str) -> ParsedRequestLLM:
    """Deterministic keyword & number parser used when Gemini is unavailable/rate-limited."""
    text = (raw_text or "").strip()
    lower = text.lower()

    # Extract people count
    people_affected = 25
    m_people = re.search(r"(\d+)\s*(?:people|persons|citizens|residents|families|patients|stranded)", lower)
    if m_people:
        num = int(m_people.group(1))
        if "families" in m_people.group(0):
            num *= 4
        people_affected = max(1, min(num, 1000))
    else:
        m_any = re.search(r"\b(\d+)\b", lower)
        if m_any:
            people_affected = max(1, min(int(m_any.group(1)), 1000))

    # Detect site hint
    site_hint: Optional[str] = None
    for kw, site_name in SITE_KEYWORDS:
        if kw in lower:
            site_hint = site_name
            break

    # Detect requested supplies
    items: Dict[SupplyType, int] = {}
    base_qty = max(10, people_affected)
    if any(w in lower for w in ("water", "drinking", "hydration", "thirst")):
        items[SupplyType.WATER] = base_qty
    if any(w in lower for w in ("food", "ration", "meal", "hungry", "kit")):
        items[SupplyType.FOOD_KITS] = max(10, people_affected // 2 or 10)
    if any(w in lower for w in ("medicine", "medical", "insulin", "first aid", "hospital", "injured", "sick", "fever")):
        items[SupplyType.MEDICINE] = max(10, people_affected // 2 or 10)
    if any(w in lower for w in ("blanket", "cold", "shelter", "cloth")):
        items[SupplyType.BLANKETS] = max(10, people_affected // 2 or 10)
    if any(w in lower for w in ("rescue", "boat", "rope", "stranded", "trapped", "life jacket", "pump")):
        items[SupplyType.RESCUE_EQUIPMENT] = max(4, min(20, people_affected // 5 or 4))

    if not items:
        items[SupplyType.WATER] = base_qty
        items[SupplyType.FOOD_KITS] = max(10, people_affected // 2 or 10)

    is_med_rescue = (
        SupplyType.MEDICINE in items
        or SupplyType.RESCUE_EQUIPMENT in items
        or any(w in lower for w in ("hospital", "stranded", "trapped", "critical", "emergency", "rescue", "medicine"))
    )

    urgency = 3
    if any(w in lower for w in ("critical", "stranded", "trapped", "urgent", "immediately", "life", "sos", "rising water")):
        urgency = 5
    elif is_med_rescue or people_affected >= 40:
        urgency = 4
    elif any(w in lower for w in ("low", "routine", "replenish")):
        urgency = 2

    return ParsedRequestLLM(
        site_hint=site_hint,
        items_requested=items,
        urgency=urgency,
        people_affected=people_affected,
        is_medical_or_rescue=is_med_rescue,
        summary=text[:140] or "Emergency flood relief request.",
    )


def explain_decision_rule_based(headline: str, detail: str) -> DecisionExplanationLLM:
    """Deterministic explanation fallback."""
    return DecisionExplanationLLM(headline=headline[:100], explanation=detail[:280])


def generate_conflict_options_rule_based(
    trigger_type: str,
    context_summary: str,
    available_alt_warehouse: Optional[str] = None,
) -> ConflictOptionsLLM:
    """Deterministic option generator for the human Approval Inbox."""
    if trigger_type == "scarce_stock":
        options = [
            ApprovalOption(
                id="opt_partial_dispatch",
                label="Approve Partial Immediate Dispatch",
                description="Reserve and dispatch available stock right away; leave remaining shortfall queued.",
                action="partial_fulfil",
            ),
            ApprovalOption(
                id="opt_alt_warehouse",
                label=f"Source from Alternative Depot ({available_alt_warehouse or 'Central/West'})",
                description="Re-assign fulfilment to a secondary depot with sufficient inventory.",
                action="source_alternative_warehouse",
                metadata={"warehouse_id": available_alt_warehouse} if available_alt_warehouse else {},
            ),
            ApprovalOption(
                id="opt_hold_order",
                label="Hold Order for Manual Stock Replenishment",
                description="Keep order in queue without consuming scarce safety buffer.",
                action="hold_order",
            ),
        ]
        rec = "opt_alt_warehouse" if available_alt_warehouse else "opt_partial_dispatch"
    elif trigger_type == "medium_hazard_reroute":
        options = [
            ApprovalOption(
                id="opt_allow_medium",
                label="Authorize Cautious Transit via Medium-Hazard Zone",
                description="Permit driver to cross medium-severity waterlogged corridor with speed advisory.",
                action="allow_medium_route",
            ),
            ApprovalOption(
                id="opt_hold_until_clear",
                label="Hold Dispatch Until Flood Recedes",
                description="Wait for hazard downgrade before dispatching vehicle.",
                action="hold_order",
            ),
        ]
        rec = "opt_allow_medium"
    else:
        options = [
            ApprovalOption(
                id="opt_escalate_ndrf",
                label="Escalate to NDRF / Boat Rescue Staging",
                description="Road access blocked or critical shortage; flag for boat/helicopter relief.",
                action="escalate_external",
            ),
            ApprovalOption(
                id="opt_partial_or_hold",
                label="Keep Queued & Re-check on Next Hazard Update",
                description="Monitor hazard polygons and auto-retry once a safe corridor opens.",
                action="hold_order",
            ),
        ]
        rec = "opt_escalate_ndrf"

    return ConflictOptionsLLM(
        summary=context_summary,
        options=options,
        recommended_option_id=rec,
    )


class GeminiAssistant:
    """Wrapper around google-genai SDK enforcing structured outputs and safe fallbacks."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._client = None

    def _get_client(self):
        if not self.settings.has_gemini_key:
            return None
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.settings.gemini_api_key)
        return self._client

    def parse_relief_request(self, raw_text: str) -> Tuple[ParsedRequestLLM, bool, bool]:
        """Parse free-text emergency request. Returns (ParsedRequestLLM, used_llm, is_fallback)."""
        try:
            client = self._get_client()
            if client is None:
                return parse_request_rule_based(raw_text), False, True

            from google.genai import types

            prompt = (
                "Extract structured emergency flood relief details from this Hyderabad disaster request.\n"
                "Valid supply types: water, food_kits, medicine, blankets, rescue_equipment.\n"
                "Estimate sensible integer quantities if not explicitly stated (e.g. ~1 water case per person, "
                "~0.5 food_kits/blankets/medicine per person).\n"
                f"Request: {raw_text}"
            )
            resp = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ParsedRequestLLM,
                    temperature=0.1,
                ),
            )
            parsed: Optional[ParsedRequestLLM] = resp.parsed
            if parsed is None or not parsed.items_requested:
                return parse_request_rule_based(raw_text), False, True
            return parsed, True, False
        except Exception:
            return parse_request_rule_based(raw_text), False, True

    def explain_decision(self, headline: str, context: str) -> Tuple[DecisionExplanationLLM, bool, bool]:
        """Explain a deterministic dispatch/replan decision. Returns (schema, used_llm, is_fallback)."""
        try:
            client = self._get_client()
            if client is None:
                return explain_decision_rule_based(headline, context), False, True

            from google.genai import types

            resp = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=(
                    "Summarize this deterministic emergency logistics action concisely for a human dispatcher.\n"
                    f"Headline: {headline}\nDetails: {context}"
                ),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=DecisionExplanationLLM,
                    temperature=0.2,
                ),
            )
            parsed: Optional[DecisionExplanationLLM] = resp.parsed
            if parsed is None:
                return explain_decision_rule_based(headline, context), False, True
            return parsed, True, False
        except Exception:
            return explain_decision_rule_based(headline, context), False, True

    def propose_conflict_options(
        self,
        trigger_type: str,
        context_summary: str,
        available_alt_warehouse: Optional[str] = None,
    ) -> Tuple[ConflictOptionsLLM, bool, bool]:
        """Generate structured resolution options for human approval inbox."""
        try:
            client = self._get_client()
            if client is None:
                return (
                    generate_conflict_options_rule_based(trigger_type, context_summary, available_alt_warehouse),
                    False,
                    True,
                )

            from google.genai import types

            prompt = (
                "Propose 2 to 3 practical emergency dispatch resolution options for a human supervisor.\n"
                "Valid option action strings: partial_fulfil, source_alternative_warehouse, "
                "allow_medium_route, escalate_external, hold_order.\n"
                f"Conflict type: {trigger_type}\n"
                f"Alternative warehouse available: {available_alt_warehouse or 'none'}\n"
                f"Context: {context_summary}"
            )
            resp = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ConflictOptionsLLM,
                    temperature=0.2,
                ),
            )
            parsed: Optional[ConflictOptionsLLM] = resp.parsed
            if parsed is None or len(parsed.options) < 2:
                return (
                    generate_conflict_options_rule_based(trigger_type, context_summary, available_alt_warehouse),
                    False,
                    True,
                )
            return parsed, True, False
        except Exception:
            return (
                generate_conflict_options_rule_based(trigger_type, context_summary, available_alt_warehouse),
                False,
                True,
            )
