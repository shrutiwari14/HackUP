"""
Evaluates a report's text and returns a priority level and estimated
repair urgency.
"""

import json

TEXT_MODEL = "gemini-3.6-flash"  # keep in sync with vision_service.VISION_MODEL; same deprecation risk applies
SEVERITY_SCORE = {"low": 1, "medium": 2, "high": 3}
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}

PRIORITY_PROMPT_TEMPLATE = """You are a civic issue triage assistant. Read the
following citizen report and assess how urgent it is to fix.

Report: "{report_text}"

Consider factors like public safety risk (e.g. exposed wiring, deep potholes,
blocked drains during monsoon) vs cosmetic/minor issues.

Respond strictly in raw JSON format with these exact keys:
{{
    "priority": "High", "Medium", or "Low",
    "estimated_urgency": "a short phrase like 'within 24 hours', 'within a week', 'non-urgent'",
    "reasoning": "one short sentence explaining why"
}}
"""


def score_priority(client, report_text: str) -> dict:
    """
    Sends a single report's text to Gemini and returns a structured
    priority/urgency assessment.
    """
    prompt = PRIORITY_PROMPT_TEMPLATE.format(report_text=report_text)

    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=prompt,
    )
    clean_text = response.text.replace("```json", "").replace("```", "").strip()
    return json.loads(clean_text)


def calculate_cluster_priority(
    report_count: int,
    severity: str | None,
    is_repeat: bool,
    near_sensitive_location: bool = False,
) -> tuple[str, str]:
    count_score = 3 if report_count >= 5 else 2 if report_count >= 3 else 1 if report_count == 2 else 0
    score = count_score + SEVERITY_SCORE.get(severity or "", 0) + (2 if is_repeat else 0)
    reasons = []
    if report_count >= 2:
        reasons.append(f"{report_count} reports (+{count_score})")
    if severity in SEVERITY_SCORE:
        reasons.append(f"{severity} severity (+{SEVERITY_SCORE[severity]})")
    else:
        reasons.append("severity pending review")
    if is_repeat:
        reasons.append("repeat issue (+2)")
    if near_sensitive_location:
        score += 2
        reasons.append("near a school or hospital (+2)")
    priority = "High" if score >= 5 else "Medium" if score >= 3 else "Low"
    return priority, "; ".join(reasons) or "No additional priority factors"


def highest_severity(*severities: str | None) -> str | None:
    valid = [severity for severity in severities if severity in SEVERITY_RANK]
    return max(valid, key=SEVERITY_RANK.__getitem__) if valid else None