import asyncio
import io
import logging
import math
import os
import re
import secrets
import time
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from PIL import Image

from ai import AI_REQUEST_TIMEOUT_SECONDS, client
from config import (
    CATEGORIES,
    CATEGORY_DEADLINE_HOURS,
    CLUSTER_DISTANCE_METERS,
    CLUSTER_SIMILARITY_THRESHOLD,
    MAX_UPLOAD_BYTES,
)
from database import SessionLocal, get_db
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
from services.vision_service import verify_pothole_image, verify_report_photo


router = APIRouter(prefix="/reports", tags=["reports"])
REPORT_CLUSTER_DISTANCE_METERS = 100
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


def _log_step_duration(step: str, started_at: float) -> None:
    LOGGER.info(
        "report_submit_timing step=%s duration_ms=%.1f",
        step,
        (time.perf_counter() - started_at) * 1000,
    )


async def _run_timed_ai_step(step: str, function, *args):
    started_at = time.perf_counter()
    try:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(function, *args),
                timeout=AI_REQUEST_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError as exc:
            raise TimeoutError(
                f"{step} timed out after {AI_REQUEST_TIMEOUT_SECONDS} seconds"
            ) from exc
    finally:
        _log_step_duration(step, started_at)


def _update_sensitive_location(
    cluster_id: int,
    latitude: float,
    longitude: float,
) -> None:
    lookup_started_at = time.perf_counter()
    try:
        lookup_succeeded, nearby_feature = nearby_sensitive_feature(latitude, longitude)
    finally:
        _log_step_duration("sensitive_location_lookup", lookup_started_at)

    if not lookup_succeeded or not nearby_feature:
        return

    db = SessionLocal()
    try:
        cluster = db.query(Cluster).filter(Cluster.id == cluster_id).one_or_none()
        if cluster is None:
            return
        cluster.near_sensitive_location = True
        cluster.nearby_feature = nearby_feature
        cluster.priority, cluster.priority_reason = calculate_cluster_priority(
            cluster.report_count,
            cluster.severity,
            cluster.is_repeat,
            cluster.near_sensitive_location,
        )
        db.commit()
    except Exception:
        db.rollback()
        LOGGER.exception("Could not save sensitive-location enrichment for cluster %s", cluster_id)
    finally:
        db.close()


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


async def validate_photo(photo: UploadFile):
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

    return data, source.convert("RGB")


def save_photo(source: Image.Image) -> str:
    upload_dir = Path(__file__).resolve().parent.parent / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.jpg"
    destination = upload_dir / filename
    source.save(destination, format="JPEG", quality=90)
    return str(destination.resolve())


def attach_report_to_cluster(
    db,
    report: Report,
    english_text: str,
    latitude: float,
    longitude: float,
    category: str,
    ai_result: dict,
    embedding: list[float] | None,
    embedding_error: Exception | None = None,
) -> tuple[str, int, bool, Cluster, list[str]]:
    if embedding_error is not None:
        report.needs_review = True
        ai_result["clustering"] = {
            "status": "needs_review",
            "reason": "Text similarity could not be calculated",
            "error": str(embedding_error),
        }

    previous_cluster = None
    nearest_repeat_distance = None
    if embedding is not None:
        for candidate in db.query(Cluster).filter(
            Cluster.category == category,
            Cluster.status == "closed",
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
                distance <= REPORT_CLUSTER_DISTANCE_METERS
                and similarity >= CLUSTER_SIMILARITY_THRESHOLD
                and (
                    nearest_repeat_distance is None
                    or distance < nearest_repeat_distance
                )
            ):
                previous_cluster = candidate
                nearest_repeat_distance = distance

    matching_cluster = None
    best_similarity = None
    if embedding is not None:
        for candidate in db.query(Cluster).filter(
            Cluster.category == category,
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
            if distance > REPORT_CLUSTER_DISTANCE_METERS:
                continue
            similarity = cosine_similarity(embedding, candidate.center_embedding)
            if similarity >= CLUSTER_SIMILARITY_THRESHOLD and (
                best_similarity is None or similarity > best_similarity
            ):
                matching_cluster = candidate
                best_similarity = similarity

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
        db.flush()
        cluster_status = "new"
    else:
        matching_cluster.report_count += 1
        if not matching_cluster.severity_overridden:
            matching_cluster.severity = highest_severity(
                matching_cluster.severity,
                report.severity,
            )
        cluster_status = "joined"
        ai_result["clustering"] = {
            "status": "joined",
            "similarity": round(best_similarity, 4),
        }

    report.cluster_id = matching_cluster.id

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

    db.flush()
    report_texts = [
        row.english_text or row.original_text
        for row in db.query(Report).filter(
            Report.cluster_id == matching_cluster.id
        ).all()
    ]

    if cluster_status == "new":
        ai_result["clustering"] = {
            "status": "new",
            "previous_cluster_id": (
                previous_cluster.id if previous_cluster else None
            ),
        }

    return (
        cluster_status,
        matching_cluster.report_count,
        matching_cluster.is_repeat,
        matching_cluster,
        report_texts,
    )


@router.post("/submit")
async def submit_report(
    background_tasks: BackgroundTasks,
    description: str = Form(...),
    photo: UploadFile = File(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    category: str = Form(""),
    db=Depends(get_db),
):
    started_at = time.perf_counter()
    try:
        return await _submit_report(
            description,
            photo,
            latitude,
            longitude,
            category,
            background_tasks,
            db,
        )
    finally:
        _log_step_duration("total", started_at)


async def _capture_ai_step(step: str, function, *args):
    try:
        return await _run_timed_ai_step(step, function, *args)
    except Exception as exc:
        return exc


async def _submit_report(
    description: str,
    photo: UploadFile,
    latitude: float,
    longitude: float,
    category: str,
    background_tasks: BackgroundTasks,
    db,
):
    validation_started_at = time.perf_counter()
    try:
        if not description.strip():
            raise HTTPException(status_code=400, detail="Description is required")
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise HTTPException(status_code=400, detail="Invalid coordinates")

        category_choice = category.strip().lower()
        if category_choice and category_choice not in CATEGORIES:
            raise HTTPException(status_code=400, detail="Unsupported civic category")
    finally:
        _log_step_duration("request_validation", validation_started_at)

    step_started_at = time.perf_counter()
    try:
        photo_bytes, pil_image = await validate_photo(photo)
    finally:
        _log_step_duration("photo_validation", step_started_at)

    ai_result: dict = {}
    intake_result, translation_result = await asyncio.gather(
        _capture_ai_step("classification", classify_report, client, description.strip()),
        _capture_ai_step("translation", translate_report, client, description.strip()),
    )
    if isinstance(intake_result, Exception):
        exc = intake_result
        LOGGER.error(
            "Report category classification failed (%s): %s",
            type(exc).__name__,
            _safe_exception_message(exc),
        )
        ai_result["intake"] = {
            "status": "needs_review",
            "reason": "AI could not determine the category and severity",
        }
        intake_result = None

    translation = None
    if isinstance(translation_result, Exception):
        exc = translation_result
        LOGGER.error(
            "Report translation failed (%s): %s",
            type(exc).__name__,
            _safe_exception_message(exc),
        )
        ai_result["translation"] = {
            "status": "needs_review",
            "reason": "Translation was unavailable; original text retained",
        }
    else:
        translation = translation_result

    category_confident = (
        intake_result is not None and intake_result["confidence"] >= 0.5
    )
    if category_confident:
        final_category = intake_result["category"]
        severity = intake_result["severity"]
    elif category_choice:
        final_category = category_choice
        severity = intake_result["severity"] if intake_result else None
    else:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "category_required",
                "message": "AI could not determine the category. Choose one to continue.",
            },
        )
    if intake_result is not None:
        ai_result["intake"] = {
            **intake_result,
            "status": "classified" if category_confident else "needs_review",
        }

    english_text = description.strip()
    translation_confident = False
    if translation is not None:
        translated_text = translation.get("normalized_text")
        if isinstance(translated_text, str) and translated_text.strip():
            english_text = translated_text.strip()
        translation_confident = float(translation.get("confidence", 0)) >= 0.5
        ai_result["translation"] = translation

    needs_review = (
        not category_confident
        or not translation_confident
    )
    photo_result, embedding_result = await asyncio.gather(
        _capture_ai_step(
            "photo_verification",
            verify_report_photo,
            client,
            pil_image,
            description.strip(),
            final_category,
        ),
        _capture_ai_step("embedding", get_embedding, client, english_text),
    )
    embedding_error = embedding_result if isinstance(embedding_result, Exception) else None
    embedding = None if embedding_error else embedding_result
    if embedding_error:
        LOGGER.error(
            "Report embedding failed (%s): %s",
            type(embedding_error).__name__,
            _safe_exception_message(embedding_error),
        )
    if isinstance(photo_result, Exception):
        exc = photo_result
        LOGGER.error(
            "Report photo verification failed (%s): %s",
            type(exc).__name__,
            _safe_exception_message(exc),
        )
        photo_verification = {
            "status": "needs_review",
            "reason": "Photo verification was unavailable; sent for manual review.",
        }
    else:
        photo_verification = photo_result
    ai_result["photo"] = photo_verification

    if photo_verification["status"] == "unrelated":
        raise HTTPException(
            status_code=422,
            detail={
                "code": "photo_unrelated",
                "message": photo_verification["reason"],
            },
        )
    if photo_verification["status"] != "verified":
        needs_review = True

    step_started_at = time.perf_counter()
    try:
        photo_path = save_photo(pil_image)
        tracking_token = secrets.token_urlsafe(32)
        report = Report(
            original_text=description.strip(),
            english_text=english_text,
            photo_path=photo_path,
            latitude=latitude,
            longitude=longitude,
            category=final_category,
            ai_suggested_category=(
                intake_result["category"] if intake_result else None
            ),
            severity=severity,
            ai_result=ai_result,
            needs_review=needs_review,
            tracking_token=tracking_token,
        )
        db.add(report)
        db.flush()
    finally:
        _log_step_duration("report_persistence", step_started_at)

    step_started_at = time.perf_counter()
    try:
        (
            cluster_status,
            cluster_size,
            is_repeat,
            cluster,
            report_texts,
        ) = attach_report_to_cluster(
            db,
            report,
            english_text,
            latitude,
            longitude,
            final_category,
            ai_result,
            embedding,
            embedding_error,
        )
    finally:
        _log_step_duration("cluster_matching", step_started_at)

    try:
        summary = await _run_timed_ai_step(
            "cluster_summary",
            generate_cluster_summary,
            client,
            report_texts,
        )
        cluster.headline = summary.get("headline")
        cluster.summary = summary.get("summary")
    except Exception as exc:
        LOGGER.error(
            "Cluster summary failed (%s): %s",
            type(exc).__name__,
            _safe_exception_message(exc),
        )
        ai_result["summary"] = {
            "status": "failure",
            "reason": "Cluster summary failed",
            "error": str(exc),
        }

    report.ai_result = ai_result
    step_started_at = time.perf_counter()
    try:
        db.commit()
    finally:
        _log_step_duration("database_commit", step_started_at)
    background_tasks.add_task(
        _update_sensitive_location,
        cluster.id,
        latitude,
        longitude,
    )

    return {
        "tracking_token": tracking_token,
        "cluster_id": report.cluster_id,
        "cluster_size": cluster_size,
        "needs_review": report.needs_review,
        "is_repeat": is_repeat,
        "suggested_category": report.ai_suggested_category,
        "severity": report.severity,
        "english_translation": english_text,
        "translation_status": (
            "translated" if translation_confident else "needs_review"
        ),
        "category": final_category,
        "cluster_status": cluster_status,
        "photo_status": photo_verification["status"],
        "photo_reason": photo_verification["reason"],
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
