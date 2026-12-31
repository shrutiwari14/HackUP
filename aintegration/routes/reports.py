import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from PIL import Image

from ai import client
from routes.auth import verify_admin
from services.embedding_service import cluster_report
from services.priority_service import score_priority
from services.repair_verification_service import verify_repair
from services.summary_service import generate_cluster_summary
from services.translation_service import translate_report
from services.vision_service import verify_pothole_image


router = APIRouter(prefix="/reports", tags=["reports"])


class ReportSubmission(BaseModel):
    report_text: str


class TranslateRequest(BaseModel):
    text: str


@router.post("/submit")
async def submit_report(payload: ReportSubmission):
    report_text = payload.report_text
    try:
        cluster_result = cluster_report(client, report_text)
        cluster = cluster_result.pop("cluster")
        summary_result = generate_cluster_summary(client, cluster["reports"])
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


@router.post("/verify-image")
async def verify_pothole(file: UploadFile = File(...)):
    if file.content_type not in ["image/jpeg", "image/png", "image/webp"]:
        raise HTTPException(status_code=400, detail="Invalid image format")

    try:
        image_bytes = await file.read()
        pil_image = Image.open(io.BytesIO(image_bytes))
        return verify_pothole_image(client, pil_image)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/verify-repair")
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

    return verify_repair(client, before_bytes, after_bytes, complaint_description)


@router.post("/translate")
async def translate_endpoint(payload: TranslateRequest):
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="Text field cannot be empty")

    return translate_report(client, payload.text)
