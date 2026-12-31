"""
Evaluates a report's text and returns a priority level and estimated
repair urgency.
"""

import json

TEXT_MODEL = "gemini-3.6-flash"  # keep in sync with vision_service.VISION_MODEL; same deprecation risk applies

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