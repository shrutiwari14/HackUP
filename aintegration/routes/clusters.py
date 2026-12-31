from pathlib import Path
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from ai import client
from config import CLUSTER_DISTANCE_METERS, CONFIRM_WINDOW_HOURS
from database import get_db
from models import Cluster, Repair, Report
from routes.auth import verify_admin
from routes.reports import haversine_meters, save_photo
from services.repair_verification_service import verify_repair
from services.escalation_service import mark_no_response_escalations
from services.priority_service import calculate_cluster_priority


router = APIRouter(prefix="/clusters", tags=["clusters"])


class AssignRequest(BaseModel):
    assignee: str


@router.get("/public/summary")
async def public_summary(db: Session = Depends(get_db)):
    report_count = db.query(func.count(Report.id)).scalar() or 0
    open_problems = db.query(Cluster).filter(Cluster.status != "closed").all()
    open_count = len(open_problems)
    resolved_count = db.query(func.count(Cluster.id)).filter(Cluster.status == "closed").scalar() or 0
    map_clusters = [
        cluster for cluster in open_problems
        if cluster.latitude is not None and cluster.longitude is not None
    ]
    return {
        "counts": {
            "reports": report_count,
            "open_clusters": open_count,
            "resolved_clusters": resolved_count,
        },
        "map_clusters": [
            {
                "latitude": cluster.latitude,
                "longitude": cluster.longitude,
                "category": cluster.category,
                "report_count": cluster.report_count,
                "status": cluster.status,
                "severity": cluster.severity,
                "priority": cluster.priority,
                "priority_reason": cluster.priority_reason,
            }
            for cluster in map_clusters
        ],
        "open_problems": [
            {
                "category": cluster.category,
                "report_count": cluster.report_count,
                "status": cluster.status,
                "severity": cluster.severity,
                "priority": cluster.priority,
                "priority_reason": cluster.priority_reason,
            }
            for cluster in open_problems
        ],
    }


@router.get("")
async def list_clusters(
    status: str | None = None,
    category: str | None = None,
    _: bool = Depends(verify_admin),
    db: Session = Depends(get_db),
):
    mark_no_response_escalations(db)
    query = db.query(Cluster)
    if status:
        query = query.filter(Cluster.status == status)
    if category:
        query = query.filter(Cluster.category.ilike(category))

    priority_rank = {"High": 0, "Medium": 1, "Low": 2}
    clusters = query.all()
    clusters.sort(
        key=lambda item: (
            priority_rank.get(item.priority, 3),
            -(item.report_count or 0),
            item.id,
        )
    )
    return [
        {
            "id": item.id,
            "category": item.category,
            "location": item.location,
            "latitude": item.latitude,
            "longitude": item.longitude,
            "status": item.status,
            "report_count": item.report_count,
            "priority": item.priority,
            "priority_reason": item.priority_reason,
            "severity": item.severity,
            "nearby_feature": item.nearby_feature,
            "deadline_at": item.deadline_at.isoformat() if item.deadline_at else None,
            "is_overdue": is_overdue(item.deadline_at),
            "assignee": item.assignee,
            "headline": item.headline,
            "summary": item.summary,
            "is_repeat": item.is_repeat,
            "previous_cluster_id": item.previous_cluster_id,
            "closed_at": item.closed_at.isoformat() if item.closed_at else None,
            "escalated": item.escalated,
            "escalation_reason": item.escalation_reason,
        }
        for item in clusters
    ]


@router.get("/{cluster_id}")
async def cluster_detail(
    cluster_id: int,
    _: bool = Depends(verify_admin),
    db: Session = Depends(get_db),
):
    cluster = db.query(Cluster).filter(Cluster.id == cluster_id).first()
    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")
    mark_no_response_escalations(db)
    previous_cluster = cluster.previous_cluster

    reports = [
        {
            "id": report.id,
            "original_text": report.original_text,
            "english_text": report.english_text,
            "photo_path": report.photo_path,
            "latitude": report.latitude,
            "longitude": report.longitude,
            "needs_review": report.needs_review,
            "ai_result": report.ai_result,
        }
        for report in cluster.reports
    ]
    repairs = [
        {
            "id": repair.id,
            "after_photo_path": repair.after_photo_path,
            "latitude": repair.latitude,
            "longitude": repair.longitude,
            "ai_result": repair.ai_result,
            "status": repair.status,
            "reason": repair.reason,
        }
        for repair in cluster.repairs
    ]
    return {
        "id": cluster.id,
        "category": cluster.category,
        "location": cluster.location,
        "latitude": cluster.latitude,
        "longitude": cluster.longitude,
        "status": cluster.status,
        "report_count": cluster.report_count,
        "priority": cluster.priority,
        "priority_reason": cluster.priority_reason,
        "severity": cluster.severity,
        "severity_overridden": cluster.severity_overridden,
        "nearby_feature": cluster.nearby_feature,
        "deadline_at": cluster.deadline_at.isoformat() if cluster.deadline_at else None,
        "is_overdue": is_overdue(cluster.deadline_at),
        "assignee": cluster.assignee,
        "headline": cluster.headline,
        "summary": cluster.summary,
        "is_repeat": cluster.is_repeat,
        "previous_cluster_id": cluster.previous_cluster_id,
        "escalated": cluster.escalated,
        "escalation_reason": cluster.escalation_reason,
        "closed_at": cluster.closed_at.isoformat() if cluster.closed_at else None,
        "previous_ticket": (
            {
                "id": previous_cluster.id,
                "closed_at": (
                    previous_cluster.closed_at.isoformat()
                    if previous_cluster.closed_at
                    else None
                ),
                "reports": [
                    {
                        "original_text": report.original_text,
                        "photo_path": report.photo_path,
                    }
                    for report in previous_cluster.reports
                ],
            }
            if previous_cluster
            else None
        ),
        "reports": reports,
        "repairs": repairs,
    }


@router.post("/{cluster_id}/assign")
async def assign_cluster(
    cluster_id: int,
    payload: AssignRequest,
    _: bool = Depends(verify_admin),
    db: Session = Depends(get_db),
):
    cluster = db.query(Cluster).filter(Cluster.id == cluster_id).first()
    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")
    if not payload.assignee.strip():
        raise HTTPException(status_code=400, detail="Assignee is required")
    cluster.assignee = payload.assignee.strip()
    cluster.status = "assigned"
    db.commit()
    return {"id": cluster.id, "status": cluster.status, "assignee": cluster.assignee}


class SeverityRequest(BaseModel):
    severity: str


def is_overdue(deadline_at: datetime | None) -> bool:
    if deadline_at is None:
        return False
    if deadline_at.tzinfo is None:
        deadline_at = deadline_at.replace(tzinfo=timezone.utc)
    return deadline_at < datetime.now(timezone.utc)


@router.patch("/{cluster_id}/severity")
async def change_cluster_severity(
    cluster_id: int,
    payload: SeverityRequest,
    _: bool = Depends(verify_admin),
    db: Session = Depends(get_db),
):
    severity = payload.severity.strip().lower()
    if severity not in {"low", "medium", "high"}:
        raise HTTPException(status_code=400, detail="Severity must be low, medium, or high")
    cluster = db.query(Cluster).filter(Cluster.id == cluster_id).first()
    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")
    cluster.severity = severity
    cluster.severity_overridden = True
    cluster.priority, cluster.priority_reason = calculate_cluster_priority(
        cluster.report_count,
        cluster.severity,
        cluster.is_repeat,
        cluster.near_sensitive_location,
    )
    db.commit()
    return {
        "id": cluster.id,
        "severity": cluster.severity,
        "priority": cluster.priority,
        "priority_reason": cluster.priority_reason,
    }


@router.post("/{cluster_id}/repair")
async def submit_repair(
    cluster_id: int,
    after_photo: UploadFile = File(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    _: bool = Depends(verify_admin),
    db: Session = Depends(get_db),
):
    cluster = db.query(Cluster).filter(Cluster.id == cluster_id).first()
    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")
    if cluster.status not in {"assigned", "awaiting_confirmation"}:
        raise HTTPException(status_code=409, detail="Cluster is not in a repair stage")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise HTTPException(status_code=400, detail="Invalid coordinates")
    if cluster.latitude is None or cluster.longitude is None:
        raise HTTPException(status_code=400, detail="Cluster location is unavailable")

    distance = haversine_meters(latitude, longitude, cluster.latitude, cluster.longitude)
    if distance > CLUSTER_DISTANCE_METERS:
        raise HTTPException(status_code=400, detail="After-photo location is outside the cluster")

    after_path, after_bytes = await save_photo(after_photo)
    before_report = next(
        (report for report in cluster.reports if report.photo_path),
        None,
    )
    if not before_report:
        raise HTTPException(status_code=400, detail="Cluster has no before photo")

    before_path = Path(before_report.photo_path)
    if not before_path.is_file():
        raise HTTPException(status_code=400, detail="Before photo is unavailable")
    before_bytes = before_path.read_bytes()

    try:
        result = verify_repair(
            client,
            before_bytes,
            after_bytes,
            before_report.english_text or before_report.original_text,
        )
        is_fixed = result.get("is_fixed") is True
        confidence = float(result.get("confidence", 0) or 0)
        passes = is_fixed and confidence >= 0.6
        if passes:
            cluster.status = "awaiting_confirmation"
            cluster.confirm_deadline = datetime.now(timezone.utc) + timedelta(
                hours=CONFIRM_WINDOW_HOURS
            )
            reason = "AI repair check passed"
        else:
            cluster.status = "assigned"
            reason = result.get("reasoning") or "AI repair check did not pass"
    except Exception as exc:
        result = {
            "is_fixed": False,
            "confidence": 0,
            "reasoning": "Repair verification failed",
            "flags": ["service_error"],
            "error": str(exc),
        }
        passes = False
        cluster.status = "assigned"
        reason = "Repair verification failed"

    repair = Repair(
        cluster_id=cluster.id,
        before_photo_path=before_report.photo_path,
        after_photo_path=after_path,
        latitude=latitude,
        longitude=longitude,
        ai_result=result,
        status="confirmed" if passes else "rejected",
        reason=reason,
    )
    db.add(repair)
    db.commit()
    return {
        "cluster_status": cluster.status,
        "ai_result": result,
        "reason": reason,
    }
