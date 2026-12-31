import json
from google import genai


def translate_report(client: genai.Client, text: str) -> dict:
    prompt = f"""
You normalize citizen civic complaint reports for an official government database.

The input may be in Hindi, a regional Indian language, Hinglish, or mixed script informal text.

Input: "{text}"

Translate and normalize this into clean, formal English suitable for an administrative record.
Preserve every factual detail (location, quantity, issue type, urgency words) exactly —
do not invent or drop information, and do not editorialize.

Return STRICT JSON only, no markdown fences, with keys:
- normalized_text (string, clean formal English)
- detected_language (string, e.g. "Hindi", "Hinglish", "English", "Bengali")
- confidence (float between 0 and 1)
"""

    response = client.models.generate_content(
        model="gemini-3.6-flash",
        contents=prompt,
    )

    raw_text = response.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        result = json.loads(raw_text)
    except json.JSONDecodeError:
        result = {
            "normalized_text": text,
            "detected_language": "unknown",
            "confidence": 0.0,
            "raw_response": raw_text,
        }

    return result