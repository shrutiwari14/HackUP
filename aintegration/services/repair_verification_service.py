import io
import json
from google import genai
from PIL import Image


def verify_repair(client: genai.Client, before_image_bytes: bytes, after_image_bytes: bytes, complaint_description: str = "") -> dict:
    before_img = Image.open(io.BytesIO(before_image_bytes))
    after_img = Image.open(io.BytesIO(after_image_bytes))

    prompt = f"""
You are a municipal infrastructure repair auditor reviewing photo evidence.

Original complaint description: "{complaint_description}"

You are given two images:
- IMAGE 1: the original citizen-reported damage (BEFORE)
- IMAGE 2: the worker's proof-of-repair photo (AFTER)

Carefully compare them. Determine whether the specific damage shown in IMAGE 1 has genuinely
been repaired in IMAGE 2. Be suspicious of: identical/near-identical images, a different
location or angle that avoids showing the damaged area, unrelated repairs, or repairs that
look staged/incomplete.

Return STRICT JSON only, no markdown fences, with keys:
- is_fixed (boolean)
- confidence (float between 0 and 1)
- reasoning (1-2 sentence explanation)
- flags (list of strings from: "same_image", "different_location", "damage_still_visible",
  "unrelated_repair", "low_confidence", or empty list if none apply)
"""

    response = client.models.generate_content(
        model="gemini-3.6-flash",
        contents=[prompt, before_img, after_img],
    )

    raw_text = response.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        result = json.loads(raw_text)
    except json.JSONDecodeError:
        result = {
            "is_fixed": False,
            "confidence": 0.0,
            "reasoning": "Model response could not be parsed as JSON.",
            "flags": ["parse_error"],
            "raw_response": raw_text,
        }

    return result