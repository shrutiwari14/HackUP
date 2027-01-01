import io
import hashlib
import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
import routes.reports as reports_routes
from database import Base, get_db
from models import Cluster, Confirmation, Repair, Report
from services.escalation_service import mark_no_response_escalations
from services.priority_service import calculate_cluster_priority
import services.proximity_service as proximity_service


@pytest.fixture
def db_session():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=test_engine)
    test_session = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    session = test_session()

    def override_get_db():
        yield session

    main.app.dependency_overrides[get_db] = override_get_db
    try:
        yield session
    finally:
        main.app.dependency_overrides.clear()
        session.close()
        test_engine.dispose()


@pytest.fixture
def client(db_session):
    with TestClient(main.app) as test_client:
        yield test_client


def image_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "gray").save(buffer, format="JPEG")
    return buffer.getvalue()


def stub_report_ai(monkeypatch, tmp_path):
    monkeypatch.setattr(
        reports_routes,
        "nearby_sensitive_feature",
        lambda latitude, longitude: (True, None),
    )
    monkeypatch.setattr(
        reports_routes,
        "classify_report",
        lambda client, text: {
            "category": "pothole",
            "severity": "high",
            "confidence": 1.0,
        },
    )
    monkeypatch.setattr(
        reports_routes,
        "translate_report",
        lambda client, text: {
            "normalized_text": text,
            "detected_language": "English",
            "confidence": 1.0,
        },
    )
    monkeypatch.setattr(
        reports_routes,
        "verify_pothole_image",
        lambda client, image: {
            "is_pothole": True,
            "confidence": "high",
            "description": "Pothole",
        },
    )
    monkeypatch.setattr(reports_routes, "get_embedding", lambda client, text: [1.0, 0.0])
    monkeypatch.setattr(
        reports_routes,
        "generate_cluster_summary",
        lambda client, texts: {"headline": "Pothole", "summary": "Road damage"},
    )

    async def save_photo(photo):
        return str(tmp_path / "report.jpg"), await photo.read()

    monkeypatch.setattr(reports_routes, "save_photo", save_photo)


def test_closed_nearby_problem_creates_high_priority_repeat(
    client, db_session, monkeypatch, tmp_path
):
    stub_report_ai(monkeypatch, tmp_path)
    previous = Cluster(
        category="pothole",
        latitude=28.6,
        longitude=77.2,
        location="28.6,77.2",
        status="closed",
        report_count=1,
        priority="Low",
        center_embedding=[1.0, 0.0],
        closed_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db_session.add(previous)
    db_session.flush()
    previous_report = Report(
        original_text="Old pothole",
        english_text="Old pothole",
        category="pothole",
        tracking_token="old-report-token",
        cluster_id=previous.id,
    )
    db_session.add(previous_report)
    db_session.commit()

    response = client.post(
        "/reports/submit",
        data={
            "description": "A pothole is back",
            "latitude": "28.6001",
            "longitude": "77.2",
            "category": "pothole",
        },
        files={"photo": ("pothole.jpg", image_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["is_repeat"] is True
    repeat = db_session.query(Cluster).filter(Cluster.id == payload["cluster_id"]).one()
    assert repeat.previous_cluster_id == previous.id
    assert repeat.priority == "High"
    assert repeat.report_count == 1


def test_reviewed_report_links_nearby_closed_ticket(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        reports_routes,
        "nearby_sensitive_feature",
        lambda latitude, longitude: (True, None),
    )
    previous = Cluster(
        category="water",
        latitude=28.6,
        longitude=77.2,
        status="closed",
        report_count=1,
        severity="medium",
        closed_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db_session.add(previous)
    db_session.flush()
    report = Report(
        original_text="Water leak reported",
        english_text="Water leak reported",
        category="water",
        latitude=28.6001,
        longitude=77.2,
        tracking_token="reviewed-repeat-token",
        severity="high",
        needs_review=True,
    )
    db_session.add(report)
    db_session.commit()

    salt = "review-test-salt"
    password = "review-test-password"
    iterations = 600000
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), iterations
    ).hex()
    monkeypatch.setenv("GOVERNMENT_USERNAME", "government")
    monkeypatch.setenv("GOVERNMENT_PASSWORD_HASH", f"pbkdf2_sha256${iterations}${salt}${digest}")
    monkeypatch.setenv("SESSION_SECRET", "review-test-session")
    login = client.post(
        "/auth/login",
        json={"username": "government", "password": password},
    )
    assert login.status_code == 200

    response = client.post(
        f"/reports/{report.id}/review",
        data={"decision": "approve"},
    )

    assert response.status_code == 200, response.text
    repeated = db_session.query(Cluster).filter(
        Cluster.id == response.json()["cluster_id"]
    ).one()
    assert repeated.is_repeat is True
    assert repeated.previous_cluster_id == previous.id
    assert repeated.priority == "High"


def test_no_confirmation_after_deadline_escalates(db_session):
    cluster = Cluster(
        category="pothole",
        latitude=28.6,
        longitude=77.2,
        status="awaiting_confirmation",
        report_count=1,
        confirm_deadline=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db_session.add(cluster)
    db_session.commit()

    count = mark_no_response_escalations(db_session)

    assert count == 1
    assert cluster.escalated is True
    assert "No citizen confirmation" in cluster.escalation_reason


def test_not_fixed_vote_reopens_and_escalates(client, db_session):
    cluster = Cluster(
        category="pothole",
        latitude=28.6,
        longitude=77.2,
        status="awaiting_confirmation",
        report_count=1,
    )
    db_session.add(cluster)
    db_session.flush()
    report = Report(
        original_text="Pothole",
        english_text="Pothole",
        category="pothole",
        tracking_token="report-token",
        cluster_id=cluster.id,
    )
    db_session.add(report)
    db_session.add(
        Repair(
            cluster_id=cluster.id,
            after_photo_path="after.jpg",
            latitude=28.6,
            longitude=77.2,
            status="confirmed",
        )
    )
    db_session.commit()

    response = client.post(
        "/reports/track/report-token/confirm",
        data={"vote": "not_fixed"},
    )

    assert response.status_code == 200, response.text
    assert cluster.status == "open"
    assert cluster.escalated is True
    assert cluster.escalation_reason == "Citizen rejected the reported repair"


def test_citizen_category_is_preserved_separately_from_ai_suggestion(
    client, db_session, monkeypatch, tmp_path
):
    stub_report_ai(monkeypatch, tmp_path)
    response = client.post(
        "/reports/submit",
        data={
            "description": "There is a fallen tree blocking traffic",
            "latitude": "28.6",
            "longitude": "77.2",
            "category": "traffic",
        },
        files={"photo": ("issue.jpg", image_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    report = db_session.query(Report).filter(
        Report.tracking_token == result["tracking_token"]
    ).one()
    assert report.category == "traffic"
    assert report.ai_suggested_category == "pothole"
    assert report.severity == "high"
    assert result["needs_review"] is True


def test_priority_explains_report_count_severity_and_repeat():
    ordinary_priority, ordinary_reason = calculate_cluster_priority(1, "low", False)
    repeat_priority, repeat_reason = calculate_cluster_priority(1, "high", True)

    assert ordinary_priority == "Low"
    assert "low severity" in ordinary_reason
    assert repeat_priority == "High"
    assert "high severity" in repeat_reason
    assert "repeat issue" in repeat_reason


def test_priority_increases_near_a_school_or_hospital():
    ordinary, _ = calculate_cluster_priority(1, "low", False)
    nearby, reason = calculate_cluster_priority(1, "low", False, True)

    assert ordinary == "Low"
    assert nearby == "Medium"
    assert "near a school or hospital" in reason


def test_overdue_category_deadline_escalates(db_session):
    from config import CATEGORY_DEADLINE_HOURS

    cluster = Cluster(
        category="water",
        latitude=28.6,
        longitude=77.2,
        status="assigned",
        report_count=1,
        created_at=datetime.now(timezone.utc) - timedelta(
            hours=CATEGORY_DEADLINE_HOURS["water"] + 1
        ),
    )
    db_session.add(cluster)
    db_session.commit()

    mark_no_response_escalations(db_session)

    assert cluster.escalated is True
    assert cluster.escalation_reason == "Category resolution deadline exceeded"


def test_public_home_data_is_database_backed_and_aggregate_only(client, db_session):
    cluster = Cluster(
        category="water",
        latitude=28.6,
        longitude=77.2,
        status="open",
        report_count=2,
        priority="Medium",
        priority_reason="2 reports (+1); medium severity (+2)",
        severity="medium",
    )
    db_session.add(cluster)
    db_session.flush()
    db_session.add(
        Report(
            original_text="Private report text",
            category="water",
            tracking_token="private-token",
            cluster_id=cluster.id,
        )
    )
    db_session.commit()

    response = client.get("/clusters/public/summary")

    assert response.status_code == 200
    data = response.json()
    assert data["counts"]["reports"] == 1
    assert data["counts"]["open_clusters"] == 1
    assert data["open_problems"][0]["category"] == "water"
    assert data["map_clusters"][0]["report_count"] == 2
    serialized = response.text
    assert "private-token" not in serialized
    assert "Private report text" not in serialized


def test_category_suggestion_endpoint_returns_mocked_ai_result(client, monkeypatch):
    monkeypatch.setattr(
        reports_routes,
        "classify_report",
        lambda client, text: {
            "category": "fallen_tree",
            "severity": "high",
            "confidence": 0.94,
        },
    )

    response = client.post(
        "/reports/suggest",
        json={"description": "A tree has fallen across the road"},
    )

    assert response.status_code == 200
    assert response.json()["category"] == "fallen_tree"
    assert response.json()["severity"] == "high"
    assert response.json()["confidence"] == 0.94


def test_category_suggestion_logs_failure_without_secrets(client, monkeypatch, caplog):
    secret = "test-gemini-secret"
    monkeypatch.setenv("GEMINI_API_KEY", secret)

    def fail_classification(client, text):
        raise RuntimeError(f"request failed key={secret}; upstream unavailable")

    monkeypatch.setattr(reports_routes, "classify_report", fail_classification)

    with caplog.at_level(logging.ERROR, logger="routes.reports"):
        response = client.post(
            "/reports/suggest",
            json={"description": "A blocked drain"},
        )

    assert response.status_code == 503
    assert "RuntimeError" in caplog.text
    assert "upstream unavailable" in caplog.text
    assert secret not in caplog.text
    assert "key=[REDACTED]" in caplog.text


def test_osm_proximity_cache_and_service_failure(monkeypatch):
    proximity_service.clear_proximity_cache()
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"elements": [{"tags": {"amenity": "school"}}]}

    def successful_lookup(*args, **kwargs):
        calls.append(1)
        return Response()

    monkeypatch.setattr(proximity_service.requests, "post", successful_lookup)
    assert proximity_service.nearby_sensitive_feature(28.6, 77.2) == (True, "school")
    assert proximity_service.nearby_sensitive_feature(28.6, 77.2) == (True, "school")
    assert len(calls) == 1

    def failed_lookup(*args, **kwargs):
        raise proximity_service.requests.RequestException("offline")

    monkeypatch.setattr(proximity_service.requests, "post", failed_lookup)
    assert proximity_service.nearby_sensitive_feature(30.0, 77.0) == (False, None)


def test_only_government_can_change_ticket_severity(client, db_session, monkeypatch):
    monkeypatch.setenv("GOVERNMENT_USERNAME", "government")
    monkeypatch.setenv("GOVERNMENT_PASSWORD_HASH", "invalid")
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    cluster = Cluster(
        category="pothole",
        latitude=28.6,
        longitude=77.2,
        status="open",
        report_count=1,
        severity="low",
    )
    db_session.add(cluster)
    db_session.commit()

    denied = client.patch(
        f"/clusters/{cluster.id}/severity",
        json={"severity": "high"},
    )
    assert denied.status_code == 401

    salt = "test-salt"
    password = "test-password"
    iterations = 600000
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), iterations
    ).hex()
    monkeypatch.setenv("GOVERNMENT_PASSWORD_HASH", f"pbkdf2_sha256${iterations}${salt}${digest}")
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret")
    login = client.post(
        "/auth/login",
        json={"username": "government", "password": password},
    )
    assert login.status_code == 200, login.text
    accepted = client.patch(
        f"/clusters/{cluster.id}/severity",
        json={"severity": "high"},
    )
    assert accepted.status_code == 200, accepted.text
    assert cluster.severity == "high"
    assert cluster.severity_overridden is True
