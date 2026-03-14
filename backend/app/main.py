from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query

from app.auth import require_role
from app.config import get_settings
from app.models import (
    AnalysisAcceptedResponse,
    AnalysisResumeRequest,
    AuditEvent,
    CaseCreateRequest,
    CaseForkRequest,
    CaseResponse,
    ClinicalQuery,
    ForkResponse,
    MetricsSnapshot,
    ReportEnvelope,
    UserContext,
    WorkflowCheckpoint,
    WorkflowSummary,
)
from app.repositories import build_repository_bundle
from app.services.agents import SpecialistAgentSuite
from app.services.orchestrator import CDSOrchestrator
from app.services.patient_data import FHIRCompatibleGateway
from app.services.rag import LiteratureRetriever
from app.services.reports import ReportRenderer
from app.services.routing import ClinicalQueryRouter
from app.services.safety import SafetyValidator
from app.services.workflow import LangGraphWorkflowEngine

settings = get_settings()
repository_bundle = build_repository_bundle(settings)
case_repository = repository_bundle.case_repository
report_repository = repository_bundle.report_repository
reasoning_repository = repository_bundle.reasoning_repository
audit_repository = repository_bundle.audit_repository
workflow_engine = LangGraphWorkflowEngine(
    settings=settings,
    retriever=LiteratureRetriever(settings),
    agents=SpecialistAgentSuite(),
    router=ClinicalQueryRouter(),
    safety_validator=SafetyValidator(settings),
)
orchestrator = CDSOrchestrator(
    settings=settings,
    patient_gateway=FHIRCompatibleGateway(),
    workflow_engine=workflow_engine,
    report_renderer=ReportRenderer(),
    case_repository=case_repository,
    report_repository=report_repository,
    reasoning_repository=reasoning_repository,
    audit_repository=audit_repository,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    workflow_engine.close()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)


def _build_case_response(case_id: str) -> CaseResponse:
    case = case_repository.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found.")
    return CaseResponse(
        case=case,
        report_available=report_repository.get(case_id) is not None,
        reasoning_available=reasoning_repository.get(case_id) is not None,
        workflow=orchestrator.get_workflow_summary(case_id),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "workflow_engine": "langgraph",
    }


@app.post("/cases", response_model=CaseResponse)
def create_case(
    payload: CaseCreateRequest,
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> CaseResponse:
    case = orchestrator.create_case(
        patient_id=payload.patient_id,
        query=ClinicalQuery(symptoms=payload.symptoms, clinical_notes=payload.clinical_notes),
        user=user,
    )
    return _build_case_response(case.case_id)


@app.get("/cases/{case_id}", response_model=CaseResponse)
def get_case(
    case_id: str,
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> CaseResponse:
    case = case_repository.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found.")
    audit_repository.log(
        AuditEvent(
            actor_id=user.user_id,
            actor_role=user.role,
            action="case.viewed",
            resource_type="case",
            resource_id=case_id,
        )
    )
    return _build_case_response(case_id)


@app.post("/cases/{case_id}/analyze", response_model=AnalysisAcceptedResponse)
def analyze_case(
    case_id: str,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> AnalysisAcceptedResponse:
    if not case_repository.get(case_id):
        raise HTTPException(status_code=404, detail="Case not found.")
    background_tasks.add_task(orchestrator.run_analysis, case_id, user)
    return AnalysisAcceptedResponse(case_id=case_id, status="queued")


@app.post("/cases/{case_id}/review", response_model=CaseResponse)
def review_case(
    case_id: str,
    payload: AnalysisResumeRequest,
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> CaseResponse:
    try:
        orchestrator.resume_analysis(case_id, user, approved=payload.approved, notes=payload.reviewer_notes)
    except KeyError:
        raise HTTPException(status_code=404, detail="Case not found.")
    return _build_case_response(case_id)


@app.post("/cases/{case_id}/fork", response_model=ForkResponse)
def fork_case(
    case_id: str,
    payload: CaseForkRequest,
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> ForkResponse:
    try:
        return orchestrator.fork_case(
            case_id,
            user,
            checkpoint_id=payload.checkpoint_id,
            clinical_notes_override=payload.clinical_notes_override,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Workflow checkpoint not found: {exc}")


@app.get("/cases/{case_id}/workflow", response_model=WorkflowSummary)
def get_workflow(
    case_id: str,
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> WorkflowSummary:
    try:
        return orchestrator.get_workflow_summary(case_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Case not found.")


@app.get("/cases/{case_id}/checkpoints", response_model=list[WorkflowCheckpoint])
def get_checkpoints(
    case_id: str,
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> list[WorkflowCheckpoint]:
    try:
        return orchestrator.get_workflow_checkpoints(case_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Case not found.")


@app.get("/cases/{case_id}/report", response_model=ReportEnvelope)
def get_report(
    case_id: str,
    format: str = Query(default=settings.default_download_format, pattern="^(pdf|txt)$"),
    user: UserContext = Depends(require_role("clinician", "admin")),
) -> ReportEnvelope:
    report = report_repository.get(case_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    audit_repository.log(
        AuditEvent(
            actor_id=user.user_id,
            actor_role=user.role,
            action="report.viewed",
            resource_type="case",
            resource_id=case_id,
            detail={"format": format},
        )
    )
    content_type, body = orchestrator.export_report(case_id, format)
    return ReportEnvelope(
        report=report,
        download_format=format,
        download_content_type=content_type,
        download_body=body,
    )


@app.get("/cases/{case_id}/reasoning")
def get_reasoning(
    case_id: str,
    user: UserContext = Depends(require_role("clinician", "admin")),
):
    trace = reasoning_repository.get(case_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Reasoning trace not found.")
    audit_repository.log(
        AuditEvent(
            actor_id=user.user_id,
            actor_role=user.role,
            action="reasoning.viewed",
            resource_type="case",
            resource_id=case_id,
        )
    )
    return trace


@app.get("/audit", response_model=list[AuditEvent])
def get_audit_events(
    case_id: str | None = None,
    user_id: str | None = None,
    action: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    user: UserContext = Depends(require_role("admin")),
) -> list[AuditEvent]:
    audit_repository.log(
        AuditEvent(
            actor_id=user.user_id,
            actor_role=user.role,
            action="audit.viewed",
            resource_type="audit",
            resource_id=case_id or "all",
        )
    )
    return audit_repository.query(case_id=case_id, user_id=user_id, action=action, limit=limit)


@app.get("/admin/review-queue", response_model=list[CaseResponse])
def get_review_queue(user: UserContext = Depends(require_role("admin"))) -> list[CaseResponse]:
    cases = orchestrator.list_review_queue()
    return [
        CaseResponse(
            case=case,
            report_available=report_repository.get(case.case_id) is not None,
            reasoning_available=reasoning_repository.get(case.case_id) is not None,
            workflow=orchestrator.get_workflow_summary(case.case_id),
        )
        for case in cases
    ]


@app.get("/admin/metrics", response_model=MetricsSnapshot)
def get_metrics(user: UserContext = Depends(require_role("admin"))) -> MetricsSnapshot:
    cases = case_repository.list_all()
    return MetricsSnapshot(
        total_cases=len(cases),
        completed_cases=sum(1 for case in cases if case.status == "completed"),
        failed_cases=sum(1 for case in cases if case.status == "failed"),
        awaiting_review_cases=sum(1 for case in cases if case.status == "awaiting_review"),
        audit_events=len(audit_repository.query(limit=10000)),
        workflow_checkpoints=sum(orchestrator.workflow_engine.checkpoint_count(case.thread_id) for case in cases),
    )
