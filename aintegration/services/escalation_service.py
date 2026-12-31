from datetime import datetime, timezone

from sqlalchemy.orm import Session

from models import Cluster, Confirmation


def mark_no_response_escalations(db: Session, now: datetime | None = None) -> int:
    current_time = now or datetime.now(timezone.utc)
    overdue_clusters = db.query(Cluster).filter(
        Cluster.status == "awaiting_confirmation",
        Cluster.confirm_deadline.isnot(None),
        Cluster.confirm_deadline <= current_time,
        Cluster.escalated.is_(False),
    ).all()
    escalated_count = 0
    for cluster in overdue_clusters:
        votes = db.query(Confirmation.id).filter(
            Confirmation.cluster_id == cluster.id
        ).first()
        if votes is None:
            cluster.escalated = True
            cluster.escalation_reason = "No citizen confirmation within the response window"
            escalated_count += 1
    if escalated_count:
        db.commit()
    return escalated_count
