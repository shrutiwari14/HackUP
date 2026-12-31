import os
import io
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Header, Depends
from services.repair_verification_service import verify_repair
from services.translation_service import translate_report
from pydantic import BaseModel
from PIL import Image

from google import genai

from services.embedding_service import cluster_report
from services.vision_service import verify_pothole_image
from services.summary_service import generate_cluster_summary
from services.priority_service import score_priority

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY is missing from .env file")

client = genai.Client(api_key=GEMINI_API_KEY)
app = FastAPI()


class ReportSubmission(BaseModel):
    report_text: str

class TranslateRequest(BaseModel):
    text: str

def verify_admin(x_admin_key: str = Header(...)):
    if x_admin_key != os.getenv("ADMIN_SECRET_KEY"):
        raise HTTPException(status_code=403, detail="Unauthorized: admin access required")
    return True

@app.post("/reports/submit")
async def submit_report(payload: ReportSubmission):
    report_text = payload.report_text
    try:
        # 1. Embed + cluster the report
        cluster_result = cluster_report(client, report_text)
        cluster = cluster_result.pop("cluster")

        # 2. Generate/refresh the cluster's headline + summary
        summary_result = generate_cluster_summary(client, cluster["reports"])

        # 3. Score priority/urgency for this individual report
        priority_result = score_priority(client, report_text)

        return {
            **cluster_result,
            "headline": summary_result["headline"],
            "summary": summary_result["summary"],
            "priority": priority_result["priority"],
            "estimated_urgency": priority_result["estimated_urgency"],
            "priority_reasoning": priority_result["reasoning"],
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/reports/verify-image")
async def verify_pothole(file: UploadFile = File(...)):
    if file.content_type not in ["image/jpeg", "image/png", "image/webp"]:
        raise HTTPException(status_code=400, detail="Invalid image format")

    try:
        image_bytes = await file.read()
        pil_image = Image.open(io.BytesIO(image_bytes))
        return verify_pothole_image(client, pil_image)

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/reports/verify-repair")
async def verify_repair_endpoint(
    before_image: UploadFile = File(...),
    after_image: UploadFile = File(...),
    complaint_description: str = Form(""),
    _: bool = Depends(verify_admin),
):
    before_bytes = await before_image.read()
    after_bytes = await after_image.read()

    if not before_bytes or not after_bytes:
        raise HTTPException(status_code=400, detail="Both before and after images are required")

    result = verify_repair(client, before_bytes, after_bytes, complaint_description)
    return result

@app.post("/reports/translate")
async def translate_endpoint(payload: TranslateRequest):
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="Text field cannot be empty")

    result = translate_report(client, payload.text)
    return result