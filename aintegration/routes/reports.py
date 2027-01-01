import io
import logging
import math
import os
import re
import secrets
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from PIL import Image

from ai import client
from config import (
    CATEGORIES,
    CATEGORY_DEADLINE_HOURS,
    CLUSTER_DISTANCE_METERS,
    CLUSTER_SIMILARITY_THRESHOLD,
    MAX_UPLOAD_BYTES,
)
from database import get_db
from models import Cluster, Confirmation, Report
from config import CONFIRMATIONS_REQUIRED
from routes.auth import verify_admin
from services.embedding_service import get_embedding
from services.intake_service import classify_report
from services.priority_service import calculate_cluster_priority, highest_severity
from services.proximity_service import nearby_sensitive_feature
from services.repair_verification_service import verify_repair
from services.summary_service import generate_cluster_summary
from services.translation_service import translate_report
from services.vision_service import verify_pothole_image


router = APIRouter(prefix="/reports", tags=["reports"])
LOGGER = logging.getLogger(__name__)
SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)(\b(?:x-goog-api-key|api[_-]?key|key|token|secret|password)\b\s*[:=]\s*)"
    r"(['\"]?)([^&,\s'\"}]+)"
)
BEARER_TOKEN_PATTERN = re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._~+/-]+=*")


class ReportSubmission(BaseModel):
    report_text: str


class TranslateRequest(BaseModel):
    text: str


class DescriptionRequest(BaseModel):
    description: str


def _safe_exception_message(exc: Exception) -> str:
    message = str(exc)
    for name, value in os.environ.items():
        if value and any(part in name.upper() for part in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            message = message.replace(value, "[REDACTED]")
    message = SECRET_ASSIGNMENT_PATTERN.sub(r"\1\2[REDACTED]", message)
    return BEARER_TOKEN_PATTERN.sub(r"\1[REDACTED]", message)


def cosine_similarity(v1, v2) -> float:
    a = [float(value) for value in v1]
    b = [float(value) for value in v2]
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)
    value = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(value)))


async def save_photo(photo: UploadFile) -> tuple[str, bytes]:
    if photo.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=400, detail="Invalid image format")

    data = await photo.read()
    if not data:
        raise HTTPException(status_code=400, detail="Photo is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Photo exceeds the upload size limit")

    try:
        source = Image.open(io.BytesIO(data))
        source.verify()
        source = Image.open(io.BytesIO(data))
        if source.format not in {"JPEG", "PNG", "WEBP"}:
            raise HTTPException(status_code=400, detail="Invalid image format")
        source.load()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid image file") from exc

    upload_dir = Path(__file__).resolve().parent.parent / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.jpg"
    destination = upload_dir / filename

    clean_image = source.convert("RGB")
    clean_image.save(destination, format="JPEG", quality=90)
    return str(destination.resolve()), data


@router.post("/submit")
async def submit_report(
    description: str = Form(...),
    photo: UploadFile = File(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    category: str = Form(...),
    db=Depends(get_db),
):
    if not description.strip():
        raise HTTPException(status_code=400, detail="Description is required")
    if not category.strip():
        raise HTTPException(status_code=400, detail="Category is required")
    category = category.strip().lower()
    if category not in CATEGORIES:
        raise HTTPException(status_code=400, detail="Unsupported civic category")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise HTTPException(status_code=400, detail="Invalid coordinates")

    photo_path, photo_bytes = await save_photo(photo)
    tracking_token = secrets.token_urlsafe(32)

    report = Report(
        original_text=description.strip(),
        english_text=description.strip(),
        photo_path=photo_path,
        latitude=latitude,
        longitude=longitude,
        category=category,
        ai_result=None,
        needs_review=False,
        tracking_token=tracking_token,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    ai_result: dict = {}
    english_text = description.strip()

    try:
        intake_result = classify_report(client, description.strip())
        report.ai_suggested_category = intake_result["category"]
        report.severity = intake_result["severity"]
        ai_result["intake"] = intake_result
        if intake_result["confidence"] < 0.5:
            report.needs_review = True
    except Exception as exc:
        ai_result["intake"] = {
            "status": "failure",
            "reason": "Category and severity suggestion failed",
            "error": str(exc),
        }
        report.needs_review = True

    try:
        translation = translate_report(client, description.strip())
        english_text = translation.get("normalized_text") or description.strip()
        ai_result["translation"] = translation
        try:
            translation_confidence = float(translation.get("confidence", 0))
        except (TypeError, ValueError):
            translation_confidence = 0.0
        if translation_confidence < 0.5:
            report.needs_review = True
    except Exception as exc:
        ai_result["translation"] = {
            "status": "failure",
            "reason": "Translation service failed",
            "error": str(exc),
        }
        report.needs_review = True

    report.english_text = english_text

    if category.lower() == "pothole":
        try:
            pil_image = Image.open(io.BytesIO(photo_bytes))
            verification = verify_pothole_image(client, pil_image)
            ai_result["photo"] = verification
            passes = (
                verification.get("is_pothole") is True
                and verification.get("confidence") in {"high", "medium"}
            )
            if not passes:
                report.needs_review = True
        except Exception as exc:
            ai_result["photo"] = {
                "status": "failure",
                "reason": "Photo verification failed",
                "error": str(exc),
            }
            report.needs_review = True
    else:
        ai_result["photo"] = {
            "status": "needs_review",
            "reason": "Automatic photo verification is only enabled for potholes",
        }
        report.needs_review = True

    db.commit()
    db.refresh(report)

    cluster_size = 0
    cluster_id = None
    is_repeat = False

    if not report.needs_review:
        embedding = None
        try:
            embedding = get_embedding(client, english_text)
        except Exception as exc:
            ai_result["clustering"] = {
                "status": "failure",
                "reason": "Text embedding failed",
                "error": str(exc),
            }
            report.needs_review = True

        if embedding is not None:
            matching_cluster = None
            previous_cluster = None
            nearest_distance = None
            closed_clusters = db.query(Cluster).filter(
                Cluster.category.ilike(category),
                Cluster.status == "closed",
                Cluster.latitude.isnot(None),
                Cluster.longitude.isnot(None),
            ).all()
            for candidate in closed_clusters:
                distance = haversine_meters(
                    latitude,
                    longitude,
                    candidate.latitude,
                    candidate.longitude,
                )
                if distance <= CLUSTER_DISTANCE_METERS and (
                    nearest_distance is None or distance < nearest_distance
                ):
                    previous_cluster = candidate
                    nearest_distance = distance

            if previous_cluster is None:
                for candidate in db.query(Cluster).filter(
                    Cluster.category.ilike(category),
                    Cluster.status != "closed",
                    Cluster.latitude.isnot(None),
                    Cluster.longitude.isnot(None),
                    Cluster.center_embedding.isnot(None),
                ).all():
                    distance = haversine_meters(
                        latitude,
                        longitude,
                        candidate.latitude,
                        candidate.longitude,
                    )
                    similarity = cosine_similarity(embedding, candidate.center_embedding)
                    if (
                        distance <= CLUSTER_DISTANCE_METERS
                        and similarity >= CLUSTER_SIMILARITY_THRESHOLD
                    ):
                        matching_cluster = candidate
                        ai_result["clustering"] = {
                            "status": "grouped",
                            "distance_meters": round(distance, 2),
                            "similarity": round(similarity, 4),
                        }
                        break

            if matching_cluster is None:

                matching_cluster = Cluster(
                    category=category,
                    location=f"{latitude:.6f},{longitude:.6f}",
                    latitude=latitude,
                    longitude=longitude,
                    status="open",
                    report_count=1,
                    center_embedding=embedding,
                    is_repeat=previous_cluster is not None,
                    previous_cluster_id=previous_cluster.id if previous_cluster else None,
                    severity=report.severity,
                    deadline_at=datetime.now(timezone.utc) + timedelta(
                        hours=CATEGORY_DEADLINE_HOURS.get(
                            category, CATEGORY_DEADLINE_HOURS["other"]
                        )
                    ),
                )
                db.add(matching_cluster)
                db.commit()
                db.refresh(matching_cluster)
                ai_result["clustering"] = {
                    "status": "repeat" if previous_cluster else "new_cluster",
                    "previous_cluster_id": previous_cluster.id if previous_cluster else None,
                    "previous_closed_at": (
                        previous_cluster.closed_at.isoformat()
                        if previous_cluster and previous_cluster.closed_at
                        else None
                    ),
                }
            else:
                matching_cluster.report_count += 1
                if not matching_cluster.severity_overridden:
                    matching_cluster.severity = highest_severity(
                        matching_cluster.severity,
                        report.severity,
                    )

            lookup_succeeded, nearby_feature = nearby_sensitive_feature(
                latitude,
                longitude,
            )
            if lookup_succeeded and nearby_feature:
                matching_cluster.near_sensitive_location = True
                matching_cluster.nearby_feature = nearby_feature
            if matching_cluster.deadline_at is None:
                created_at = matching_cluster.created_at or datetime.now(timezone.utc)
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)
                matching_cluster.deadline_at = created_at + timedelta(
                    hours=CATEGORY_DEADLINE_HOURS.get(
                        category, CATEGORY_DEADLINE_HOURS["other"]
                    )
                )
            matching_cluster.priority, matching_cluster.priority_reason = calculate_cluster_priority(
                matching_cluster.report_count,
                matching_cluster.severity,
                matching_cluster.is_repeat,
                matching_cluster.near_sensitive_location,
            )
            report.cluster_id = matching_cluster.id
            cluster_id = matching_cluster.id
            cluster_size = matching_cluster.report_count
            is_repeat = matching_cluster.is_repeat

            try:
                report_texts = [
                    row.english_text or row.original_text
                    for row in matching_cluster.reports
                ]
                summary = generate_cluster_summary(client, report_texts)
                matching_cluster.headline = summary.get("headline")
                matching_cluster.summary = summary.get("summary")
            except Exception as exc:
                ai_result["summary"] = {
                    "status": "failure",
                    "reason": "Cluster summary failed",
                    "error": str(exc),
                }

    report.ai_result = ai_result
    db.commit()

    return {
        "tracking_token": tracking_token,
        "cluster_id": cluster_id,
        "cluster_size": cluster_size,
        "needs_review": report.needs_review,
        "is_repeat": is_repeat,
        "suggested_category": report.ai_suggested_category,
        "severity": report.severity,
    }


@router.post("/suggest")
async def suggest_intake(payload: DescriptionRequest):
    if not payload.description.strip():
        raise HTTPException(status_code=400, detail="Description is required")
    try:
        return classify_report(client, payload.description.strip())
    except Exception as exc:
        LOGGER.error(
            "AI suggestion failed (%s): %s",
            type(exc).__name__,
            _safe_exception_message(exc),
        )
        raise HTTPException(status_code=503, detail="AI suggestion is unavailable") from exc


@router.post("/verify-image")
async def verify_pothole(
    file: UploadFile = File(...),
    _: bool = Depends(verify_admin),
):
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


@router.get("/review-queue")
async def review_queue(
    _: bool = Depends(verify_admin),
    db=Depends(get_db),
):
    reports = db.query(Report).filter(Report.needs_review.is_(True)).order_by(
        Report.created_at.asc()
    ).all()
    return [
        {
            "id": report.id,
            "original_text": report.original_text,
            "category": report.category,
            "suggested_category": report.ai_suggested_category,
            "severity": report.severity,
            "photo_path": report.photo_path,
            "ai_result": report.ai_result,
        }
        for report in reports
    ]


@router.post("/{report_id}/review")
async def review_report(
    report_id: int,
    decision: str = Form(...),
    _: bool = Depends(verify_admin),
    db=Depends(get_db),
):
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    decision = decision.strip().lower()
    if decision not in {"approve", "reject"}:
        raise HTTPException(status_code=400, detail="Decision must be approve or reject")

    if decision == "reject":
        report.needs_review = False
        report.cluster_id = None
        report.ai_result = {**(report.ai_result or {}), "review_status": "rejected"}
        db.commit()
        return {"id": report.id, "status": "rejected"}

    report.needs_review = False
    report.ai_result = {**(report.ai_result or {}), "review_status": "approved"}
    previous_cluster = None
    if report.cluster_id:
        cluster = db.query(Cluster).filter(Cluster.id == report.cluster_id).first()
    else:
        cluster = None
        closest_distance = None
        for candidate in db.query(Cluster).filter(
            Cluster.category.ilike(report.category),
            Cluster.status == "closed",
            Cluster.latitude.isnot(None),
            Cluster.longitude.isnot(None),
        ).all():
            distance = haversine_meters(
                report.latitude,
                report.longitude,
                candidate.latitude,
                candidate.longitude,
            )
            if distance <= CLUSTER_DISTANCE_METERS and (
                closest_distance is None or distance < closest_distance
            ):
                previous_cluster = candidate
                closest_distance = distance
        if previous_cluster is None:
            for candidate in db.query(Cluster).filter(
                Cluster.category.ilike(report.category),
                Cluster.status != "closed",
                Cluster.latitude.isnot(None),
                Cluster.longitude.isnot(None),
            ).all():
                if haversine_meters(
                    report.latitude,
                    report.longitude,
                    candidate.latitude,
                    candidate.longitude,
                ) <= CLUSTER_DISTANCE_METERS:
                    cluster = candidate
                    break

    if cluster is None:
        lookup_succeeded, nearby_feature = nearby_sensitive_feature(
            report.latitude,
            report.longitude,
        )
        cluster = Cluster(
            category=report.category,
            location=f"{report.latitude:.6f},{report.longitude:.6f}",
            latitude=report.latitude,
            longitude=report.longitude,
            status="open",
            report_count=0,
            priority="Low",
            severity=report.severity,
            is_repeat=previous_cluster is not None,
            previous_cluster_id=previous_cluster.id if previous_cluster else None,
            near_sensitive_location=lookup_succeeded and nearby_feature is not None,
            nearby_feature=nearby_feature if lookup_succeeded else None,
            deadline_at=datetime.now(timezone.utc) + timedelta(
                hours=CATEGORY_DEADLINE_HOURS.get(
                    report.category, CATEGORY_DEADLINE_HOURS["other"]
                )
            ),
        )
        db.add(cluster)
        db.commit()
        db.refresh(cluster)

    report.cluster_id = cluster.id
    cluster.report_count = db.query(Report).filter(
        Report.cluster_id == cluster.id,
        Report.needs_review.is_(False),
    ).count()
    if not cluster.severity_overridden:
        cluster.severity = highest_severity(cluster.severity, report.severity)
    cluster.priority, cluster.priority_reason = calculate_cluster_priority(
        cluster.report_count,
        cluster.severity,
        cluster.is_repeat,
        cluster.near_sensitive_location,
    )
    db.commit()
    return {"id": report.id, "status": "approved", "cluster_id": cluster.id}


@router.get("/track/{token}")
async def track_report(token: str, db=Depends(get_db)):
    from services.escalation_service import mark_no_response_escalations

    mark_no_response_escalations(db)
    report = db.query(Report).filter(Report.tracking_token == token).first()
    if not report:
        raise HTTPException(status_code=404, detail="Tracking report not found")

    cluster = report.cluster if report.cluster_id else None
    after_photo = None
    if cluster and cluster.repairs:
        latest = max(cluster.repairs, key=lambda repair: repair.created_at)
        after_photo = latest.after_photo_path

    review_status = (report.ai_result or {}).get("review_status")
    if review_status == "rejected":
        report_status = "rejected"
    elif report.needs_review:
        report_status = "needs_review"
    elif cluster:
        report_status = "submitted"
    else:
        report_status = "pending_review"

    return {
        "report_status": report_status,
        "cluster_status": cluster.status if cluster else "pending_review",
        "cluster_size": cluster.report_count if cluster else 0,
        "after_photo": after_photo,
    }


@router.post("/track/{token}/confirm")
async def confirm_report(
    token: str,
    vote: str = Form(...),
    db=Depends(get_db),
):
    from services.escalation_service import mark_no_response_escalations

    mark_no_response_escalations(db)
    report = db.query(Report).filter(Report.tracking_token == token).first()
    if not report:
        raise HTTPException(status_code=404, detail="Tracking report not found")
    if not report.cluster_id:
        raise HTTPException(status_code=409, detail="Report is not in a cluster")

    cluster = db.query(Cluster).filter(Cluster.id == report.cluster_id).first()
    if cluster.status != "awaiting_confirmation":
        raise HTTPException(status_code=409, detail="Cluster is not awaiting confirmation")

    confirmed_after_photos = [
        repair for repair in cluster.repairs if repair.status == "confirmed"
    ]
    if not confirmed_after_photos:
        raise HTTPException(status_code=409, detail="No verified after photo is available")

    vote = vote.strip().lower()
    if vote not in {"fixed", "not_fixed"}:
        raise HTTPException(status_code=400, detail="Vote must be fixed or not_fixed")

    existing = db.query(Confirmation).filter(
        Confirmation.report_id == report.id
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="This report has already voted")

    db.add(Confirmation(
        report_id=report.id,
        cluster_id=cluster.id,
        vote=vote,
    ))
    db.commit()

    confirmations = db.query(Confirmation).filter(
        Confirmation.cluster_id == cluster.id
    ).all()
    fixed = sum(1 for confirmation in confirmations if confirmation.vote == "fixed")
    not_fixed = sum(1 for confirmation in confirmations if confirmation.vote == "not_fixed")
    required = min(max(1, int(__import__("os").getenv("CONFIRMATIONS_REQUIRED", "3"))), cluster.report_count)

    if fixed >= required and fixed > not_fixed:
        cluster.status = "closed"
        from datetime import datetime, timezone

        cluster.closed_at = datetime.now(timezone.utc)
    elif not_fixed >= required and not_fixed >= fixed:
        cluster.status = "open"

    if vote == "not_fixed":
        cluster.status = "open"
        cluster.escalated = True
        cluster.escalation_reason = "Citizen rejected the reported repair"

    db.commit()
    return {
        "cluster_status": cluster.status,
        "fixed": fixed,
        "not_fixed": not_fixed,
        "required": required,
    }
