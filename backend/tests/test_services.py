from app.config import get_settings
from app.models import ClinicalQuery, PatientCase, ReviewDecision
from app.services.agents import SpecialistAgentSuite
from app.services.patient_data import MockPatientGateway
from app.services.rag import LiteratureRetriever
from app.services.safety import SafetyValidator
from app.services.workflow import LangGraphWorkflowEngine


def test_patient_gateway_returns_normalized_record():
    record = MockPatientGateway().fetch_patient("patient-001")
    assert record.patient_id == "patient-001"
    assert "type 2 diabetes" in record.medical_history


def test_retriever_returns_citations_for_cardiac_query():
    gateway = MockPatientGateway()
    record = gateway.fetch_patient("patient-002")
    citations = LiteratureRetriever().search("chest pain troponin", record)
    assert citations
    assert any("Chest Pain" in citation.title for citation in citations)


def test_specialist_agents_identify_bleeding_risk():
    gateway = MockPatientGateway()
    record = gateway.fetch_patient("patient-002")
    citations = LiteratureRetriever().search("warfarin aspirin interaction", record)
    opinions = SpecialistAgentSuite().analyze(["bruising"], "Medication review requested", record, citations)
    pharmacy_opinion = next(opinion for opinion in opinions if opinion.specialty == "pharmacy")
    assert pharmacy_opinion.ranked_diagnoses


def test_safety_validator_flags_low_confidence():
    settings = get_settings()
    validator = SafetyValidator(settings)
    case = PatientCase(
        patient_id="patient-001",
        submitted_by="clinician-1",
        query=ClinicalQuery(symptoms=["fatigue"], clinical_notes="Vague symptoms"),
    )
    case.normalized_record = MockPatientGateway().fetch_patient("patient-001")
    result = validator.validate(case, [])
    assert result.low_confidence is True
    assert result.approved is True


def test_langgraph_workflow_interrupts_and_resumes():
    settings = get_settings()
    engine = LangGraphWorkflowEngine(
        settings=settings,
        retriever=LiteratureRetriever(),
        agents=SpecialistAgentSuite(),
        safety_validator=SafetyValidator(settings),
    )
    case = PatientCase(
        patient_id="patient-002",
        submitted_by="clinician-1",
        query=ClinicalQuery(symptoms=["chest pain"], clinical_notes="High-risk anticoagulant history"),
    )
    case.normalized_record = MockPatientGateway().fetch_patient("patient-002")

    result = engine.invoke(case)
    assert "__interrupt__" in result

    resumed = engine.resume(
        case,
        ReviewDecision(
            approved=True,
            reviewer_id="clinician-1",
            reviewer_role="clinician",
            notes="Approved for release.",
        ),
    )
    assert resumed["final_status"] == "completed"
