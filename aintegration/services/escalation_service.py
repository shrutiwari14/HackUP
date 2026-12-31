from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from config import CATEGORY_DEADLINE_HOURS
from models import Cluster, Confirmation


def mark_no_response_escalations(db: Session, now: datetime | None = None) -> int:
    current_time = now or datetime.now(timezone.utc)
    clusters = db.query(Cluster).filter(Cluster.status != "closed").all()
    escalated_count = 0
    changed = False
    for cluster in clusters:
        if cluster.deadline_at is None:
            created_at = cluster.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            hours = CATEGORY_DEADLINE_HOURS.get(cluster.category, CATEGORY_DEADLINE_HOURS["other"])
            cluster.deadline_at = created_at + timedelta(hours=hours)
            changed = True

        deadline = cluster.deadline_at
        if deadline and deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if deadline and deadline <= current_time and not cluster.escalated:
            cluster.escalated = True
            cluster.escalation_reason = "Category resolution deadline exceeded"
            escalated_count += 1

        confirm_deadline = cluster.confirm_deadline
        if confirm_deadline and confirm_deadline.tzinfo is None:
            confirm_deadline = confirm_deadline.replace(tzinfo=timezone.utc)
        if (
            cluster.status == "awaiting_confirmation"
            and confirm_deadline
            and confirm_deadline <= current_time
            and not cluster.escalated
        ):
            votes = db.query(Confirmation.id).filter(
                Confirmation.cluster_id == cluster.id
            ).first()
            if votes is None:
                cluster.escalated = True
                cluster.escalation_reason = "No citizen confirmation within the response window"
                escalated_count += 1
            changed = True
    if changed or escalated_count:
        db.commit()
    return escalated_count
