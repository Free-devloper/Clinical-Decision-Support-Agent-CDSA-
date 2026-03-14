from collections.abc import Iterator

from langgraph.checkpoint.base import BaseCheckpointSaver

from app.config import get_settings
from app.models import ClinicalQuery, PatientCase, ReviewDecision
from app.services.agents import SpecialistAgentSuite
from app.services.patient_data import MockPatientGateway
from app.services.rag import LiteratureRetriever
from app.services.routing import ClinicalQueryRouter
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
        router=ClinicalQueryRouter(),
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


def test_query_router_selects_relevant_specialties():
    record = MockPatientGateway().fetch_patient("patient-002")
    specialties, hints = ClinicalQueryRouter().select(
        ["chest pain"],
        "Patient has elevated troponin and is taking warfarin.",
        record,
    )
    assert "cardiology" in specialties
    assert "pharmacy" in specialties
    assert hints


def test_workflow_uses_postgres_checkpointer_when_configured(monkeypatch):
    events: list[str] = []

    class DummySaver(BaseCheckpointSaver):
        def setup(self):
            events.append("setup")

        def get_tuple(self, config):
            return None

        def list(self, config, *, filter=None, before=None, limit=None) -> Iterator[object]:
            return iter(())

        def put(self, config, checkpoint, metadata, new_versions):
            return config

        def put_writes(self, config, writes, task_id, task_path=""):
            return None

    class DummyContext:
        def __enter__(self):
            events.append("enter")
            return DummySaver()

        def __exit__(self, exc_type, exc, tb):
            events.append("exit")

    monkeypatch.setattr(
        "app.services.workflow.PostgresSaver.from_conn_string",
        lambda conn_string: DummyContext(),
    )
    settings = get_settings().model_copy(
        update={
            "checkpoint_backend": "postgres",
            "database_url": "postgresql+psycopg://cdsa:cdsa@localhost:5432/cdsa",
        }
    )
    engine = LangGraphWorkflowEngine(
        settings=settings,
        retriever=LiteratureRetriever(),
        agents=SpecialistAgentSuite(),
        router=ClinicalQueryRouter(),
        safety_validator=SafetyValidator(settings),
    )
    assert events[:2] == ["enter", "setup"]
    engine.close()
    assert "exit" in events
