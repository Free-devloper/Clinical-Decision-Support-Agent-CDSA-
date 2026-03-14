from app.models import AuditEvent, ClinicalQuery, PatientCase
from app.repositories import SQLAuditRepository, SQLCaseRepository, SQLStorage


def test_sql_case_repository_persists_and_reads_case():
    storage = SQLStorage("sqlite+pysqlite:///:memory:")
    repository = SQLCaseRepository(storage)

    case = PatientCase(
        patient_id="patient-001",
        submitted_by="clinician-1",
        query=ClinicalQuery(symptoms=["fatigue"], clinical_notes="Persistence smoke test"),
        status="awaiting_review",
        review_required=True,
    )
    repository.save(case)

    loaded = repository.get(case.case_id)
    assert loaded is not None
    assert loaded.case_id == case.case_id
    assert loaded.review_required is True
    assert loaded.status == "awaiting_review"


def test_sql_audit_repository_filters_events():
    storage = SQLStorage("sqlite+pysqlite:///:memory:")
    repository = SQLAuditRepository(storage)
    repository.log(
        AuditEvent(
            actor_id="clinician-1",
            actor_role="clinician",
            action="case.viewed",
            resource_type="case",
            resource_id="case-1",
        )
    )
    repository.log(
        AuditEvent(
            actor_id="admin-1",
            actor_role="admin",
            action="audit.viewed",
            resource_type="audit",
            resource_id="all",
        )
    )

    filtered = repository.query(case_id="case-1")
    assert len(filtered) == 1
    assert filtered[0].action == "case.viewed"
