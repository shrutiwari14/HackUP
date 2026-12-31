"""
Generates a short headline and summary for a cluster of grouped reports.
"""

import json

TEXT_MODEL = "gemini-3.6-flash"  # keep in sync with vision_service.VISION_MODEL; same deprecation risk applies

SUMMARY_PROMPT_TEMPLATE = """You are summarizing a cluster of citizen civic
complaints that have been grouped together because they describe the same
underlying issue.

Here are the individual reports in this cluster:
{reports_block}

Respond strictly in raw JSON format with these exact keys:
{{
    "headline": "a punchy 1-sentence headline (max ~10 words) naming the issue",
    "summary": "a 1-2 sentence summary combining what all these reports describe"
}}
"""


def generate_cluster_summary(client, report_texts: list[str]) -> dict:
    """
    Takes all report texts belonging to one cluster and asks Gemini to
    produce a short headline + summary describing the cluster as a whole.
    """
    reports_block = "\n".join(f"- {text}" for text in report_texts)
    prompt = SUMMARY_PROMPT_TEMPLATE.format(reports_block=reports_block)

    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=prompt,
    )
    clean_text = response.text.replace("```json", "").replace("```", "").strip()
    return json.loads(clean_text)