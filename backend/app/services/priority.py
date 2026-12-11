"""Deterministic priority scoring for disaster relief orders."""


def compute_priority_score(
    urgency: int,
    people_affected: int,
    vulnerability: float,
    wait_minutes: float = 0.0,
    is_medical_or_rescue: bool = False,
) -> float:
    """Compute bounded deterministic priority score in [0, 105].

    Weights:
    - urgency (1..5): 40 pts
    - people_affected (capped at 200): 25 pts
    - vulnerability (0.0..1.0): 20 pts
    - wait_minutes (capped at 120m): 15 pts
    - medical/rescue tie-breaker: +5 pts
    """
    clamped_urgency = max(1, min(5, int(urgency)))
    clamped_people = max(1, min(200, int(people_affected)))
    clamped_vuln = max(0.0, min(1.0, float(vulnerability)))
    clamped_wait = max(0.0, min(120.0, float(wait_minutes)))

    urgency_pts = (clamped_urgency / 5.0) * 40.0
    people_pts = (clamped_people / 200.0) * 25.0
    vuln_pts = clamped_vuln * 20.0
    wait_pts = (clamped_wait / 120.0) * 15.0
    med_bonus = 5.0 if is_medical_or_rescue else 0.0

    return round(urgency_pts + people_pts + vuln_pts + wait_pts + med_bonus, 2)
