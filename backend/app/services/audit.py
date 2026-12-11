"""Audit logging helper for recording every agent action with timestamp, I/O, and reason."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.db.models import AgentLog


def record_agent_log(
    db: Session,
    agent_name: str,
    action: str,
    input_data: Dict[str, Any],
    output_data: Dict[str, Any],
    reason: str,
    order_id: Optional[str] = None,
    used_llm: bool = False,
    is_fallback: bool = False,
) -> AgentLog:
    """Persist an AgentLog row inside the active database session."""
    entry = AgentLog(
        timestamp=datetime.now(timezone.utc),
        agent_name=agent_name,
        action=action,
        order_id=order_id,
        input_json=input_data,
        output_json=output_data,
        reason=reason,
        used_llm=used_llm,
        is_fallback=is_fallback,
    )
    db.add(entry)
    db.flush()
    return entry
