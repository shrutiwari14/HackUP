"""
Handles image-based pothole/damage verification.
"""

import json

VISION_MODEL = "gemini-3.6-flash"  # gemini-1.5-flash and gemini-2.5-flash are both deprecated as of Aug 2026

VERIFY_PROMPT = """Analyze if this photo shows a real road pothole or street damage.
Respond strictly in raw JSON format with these exact keys:
{
    "is_pothole": true or false,
    "confidence": "high", "medium", or "low",
    "description": "brief description of what is seen"
}"""


def verify_pothole_image(client, pil_image):
    """
    Sends an image to Gemini vision model and returns the parsed JSON
    verdict on whether it shows a real pothole/road damage.
    """
    response = client.models.generate_content(
        model=VISION_MODEL,
        contents=[VERIFY_PROMPT, pil_image],
    )
    clean_text = response.text.replace("```json", "").replace("```", "").strip()
    return json.loads(clean_text)