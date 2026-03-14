from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)
CLINICIAN_HEADERS = {"Authorization": "Bearer dev:clinician-1:clinician"}
ADMIN_HEADERS = {"Authorization": "Bearer dev:admin-1:admin"}


def test_clinician_can_submit_case_generate_report_and_view_reasoning():
    create_response = client.post(
        "/cases",
        headers=CLINICIAN_HEADERS,
        json={
            "patient_id": "patient-003",
            "symptoms": ["fever", "cough"],
            "clinical_notes": "Patient has fever, productive cough, and lower oxygen saturation.",
        },
    )
    assert create_response.status_code == 200
    case_id = create_response.json()["case"]["case_id"]

    analyze_response = client.post(f"/cases/{case_id}/analyze", headers=CLINICIAN_HEADERS)
    assert analyze_response.status_code == 200

    case_response = client.get(f"/cases/{case_id}", headers=CLINICIAN_HEADERS)
    assert case_response.status_code == 200
    assert case_response.json()["case"]["status"] == "completed"

    report_response = client.get(
        f"/cases/{case_id}/report",
        headers=CLINICIAN_HEADERS,
        params={"format": "txt"},
    )
    assert report_response.status_code == 200
    assert report_response.json()["report"]["ranked_diagnoses"][0]["label"] == "Community acquired pneumonia"

    reasoning_response = client.get(f"/cases/{case_id}/reasoning", headers=CLINICIAN_HEADERS)
    assert reasoning_response.status_code == 200
    assert reasoning_response.json()["execution_log"]


def test_low_confidence_case_waits_for_human_review_and_can_be_approved():
    create_response = client.post(
        "/cases",
        headers=CLINICIAN_HEADERS,
        json={
            "patient_id": "patient-001",
            "symptoms": ["fatigue"],
            "clinical_notes": "Symptoms are vague and need clinician confirmation.",
        },
    )
    case_id = create_response.json()["case"]["case_id"]

    analyze_response = client.post(f"/cases/{case_id}/analyze", headers=CLINICIAN_HEADERS)
    assert analyze_response.status_code == 200

    workflow_response = client.get(f"/cases/{case_id}/workflow", headers=CLINICIAN_HEADERS)
    assert workflow_response.status_code == 200
    assert workflow_response.json()["waiting_for_review"] is True

    checkpoints_response = client.get(f"/cases/{case_id}/checkpoints", headers=CLINICIAN_HEADERS)
    assert checkpoints_response.status_code == 200
    assert checkpoints_response.json()[0]["interrupts"]

    review_response = client.post(
        f"/cases/{case_id}/review",
        headers=CLINICIAN_HEADERS,
        json={"approved": True, "reviewer_notes": "Proceed with clinician follow-up."},
    )
    assert review_response.status_code == 200
    assert review_response.json()["case"]["status"] == "completed"


def test_reviewer_can_reject_case_and_fork_from_checkpoint():
    create_response = client.post(
        "/cases",
        headers=CLINICIAN_HEADERS,
        json={
            "patient_id": "patient-002",
            "symptoms": ["chest pain"],
            "clinical_notes": "Patient is on warfarin and aspirin with possible ACS.",
        },
    )
    case_id = create_response.json()["case"]["case_id"]

    client.post(f"/cases/{case_id}/analyze", headers=CLINICIAN_HEADERS)
    checkpoints = client.get(f"/cases/{case_id}/checkpoints", headers=CLINICIAN_HEADERS).json()

    reject_response = client.post(
        f"/cases/{case_id}/review",
        headers=CLINICIAN_HEADERS,
        json={"approved": False, "reviewer_notes": "Need manual cardiology review before release."},
    )
    assert reject_response.status_code == 200
    assert reject_response.json()["case"]["status"] == "rejected"

    fork_response = client.post(
        f"/cases/{case_id}/fork",
        headers=CLINICIAN_HEADERS,
        json={
            "checkpoint_id": checkpoints[0]["checkpoint_id"],
            "clinical_notes_override": "Forked scenario with stabilized anticoagulation history.",
        },
    )
    assert fork_response.status_code == 200
    assert fork_response.json()["forked_case"]["parent_case_id"] == case_id


def test_admin_can_view_audit_log_and_review_queue():
    response = client.get("/audit", headers=ADMIN_HEADERS)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

    queue_response = client.get("/admin/review-queue", headers=ADMIN_HEADERS)
    assert queue_response.status_code == 200


def test_non_admin_cannot_view_audit_log():
    response = client.get("/audit", headers=CLINICIAN_HEADERS)
    assert response.status_code == 403
