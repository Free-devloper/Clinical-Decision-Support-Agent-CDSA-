from __future__ import annotations

from app.config import Settings
from app.models import (
    AuditEvent,
    ClinicalQuery,
    DiagnosticReport,
    DiagnosisCandidate,
    EvidenceCitation,
    ForkResponse,
    PatientCase,
    ReasoningTrace,
    ReviewDecision,
    SafetyValidationResult,
    SpecialistOpinion,
    UserContext,
    WorkflowCheckpoint,
    WorkflowSummary,
)
from app.repositories import AuditRepository, CaseRepository, ReasoningRepository, ReportRepository
from app.services.patient_data import PatientDataGateway
from app.services.reports import ReportRenderer
from app.services.workflow import LangGraphWorkflowEngine


class CDSOrchestrator:
    def __init__(
        self,
        settings: Settings,
        patient_gateway: PatientDataGateway,
        workflow_engine: LangGraphWorkflowEngine,
        report_renderer: ReportRenderer,
        case_repository: CaseRepository,
        report_repository: ReportRepository,
        reasoning_repository: ReasoningRepository,
        audit_repository: AuditRepository,
    ) -> None:
        self.settings = settings
        self.patient_gateway = patient_gateway
        self.workflow_engine = workflow_engine
        self.report_renderer = report_renderer
        self.case_repository = case_repository
        self.report_repository = report_repository
        self.reasoning_repository = reasoning_repository
        self.audit_repository = audit_repository

    def create_case(
        self,
        patient_id: str,
        query: ClinicalQuery,
        user: UserContext,
        parent_case_id: str | None = None,
    ) -> PatientCase:
        case = PatientCase(
            patient_id=patient_id,
            query=query,
            submitted_by=user.user_id,
            parent_case_id=parent_case_id,
        )
        case.normalized_record = self.patient_gateway.fetch_patient(patient_id)
        self.case_repository.save(case)
        self.audit_repository.log(
            AuditEvent(
                actor_id=user.user_id,
                actor_role=user.role,
                action="case.created",
                resource_type="case",
                resource_id=case.case_id,
                detail={"patient_id": patient_id, "thread_id": case.thread_id},
            )
        )
        self.audit_repository.log(
            AuditEvent(
                actor_id=user.user_id,
                actor_role=user.role,
                action="patient.accessed",
                resource_type="patient",
                resource_id=patient_id,
                detail={"case_id": case.case_id},
            )
        )
        if parent_case_id:
            self.audit_repository.log(
                AuditEvent(
                    actor_id=user.user_id,
                    actor_role=user.role,
                    action="case.forked",
                    resource_type="case",
                    resource_id=case.case_id,
                    detail={"parent_case_id": parent_case_id},
                )
            )
        return case

    def run_analysis(self, case_id: str, user: UserContext) -> DiagnosticReport | None:
        case = self._get_case(case_id)
        case.status = "running"
        case.last_error = None
        self.case_repository.save(case)
        self.audit_repository.log(
            AuditEvent(
                actor_id=user.user_id,
                actor_role=user.role,
                action="analysis.started",
                resource_type="case",
                resource_id=case_id,
            )
        )
        try:
            self.workflow_engine.invoke(case)
            self._sync_case_artifacts(case, user)
            return self.report_repository.get(case_id)
        except Exception as exc:
            case.status = "failed"
            case.last_error = str(exc)
            self.case_repository.save(case)
            self.audit_repository.log(
                AuditEvent(
                    actor_id=user.user_id,
                    actor_role=user.role,
                    action="analysis.failed",
                    resource_type="case",
                    resource_id=case_id,
                    detail={"error": str(exc)},
                )
            )
            raise

    def resume_analysis(self, case_id: str, user: UserContext, approved: bool, notes: str | None) -> PatientCase:
        case = self._get_case(case_id)
        decision = ReviewDecision(
            approved=approved,
            reviewer_id=user.user_id,
            reviewer_role=user.role,
            notes=notes,
        )
        self.workflow_engine.resume(case, decision)
        case.review_decision = decision
        self.audit_repository.log(
            AuditEvent(
                actor_id=user.user_id,
                actor_role=user.role,
                action="analysis.resumed",
                resource_type="case",
                resource_id=case_id,
                detail={"approved": str(approved).lower()},
            )
        )
        self._sync_case_artifacts(case, user)
        return case

    def fork_case(
        self,
        case_id: str,
        user: UserContext,
        checkpoint_id: str | None = None,
        clinical_notes_override: str | None = None,
    ) -> ForkResponse:
        source = self._get_case(case_id)
        state_values = self.workflow_engine.checkpoint_state_values(source.thread_id, checkpoint_id)
        query = ClinicalQuery(
            symptoms=list(state_values.get("symptoms", source.query.symptoms)),
            clinical_notes=clinical_notes_override
            or state_values.get("clinical_notes")
            or source.query.clinical_notes,
        )
        forked_case = self.create_case(
            patient_id=source.patient_id,
            query=query,
            user=user,
            parent_case_id=source.case_id,
        )
        workflow = self.get_workflow_summary(forked_case.case_id)
        return ForkResponse(source_case_id=source.case_id, forked_case=forked_case, workflow=workflow)

    def get_workflow_summary(self, case_id: str) -> WorkflowSummary:
        case = self._get_case(case_id)
        return self.workflow_engine.summarize(case.thread_id)

    def get_workflow_checkpoints(self, case_id: str) -> list[WorkflowCheckpoint]:
        case = self._get_case(case_id)
        return self.workflow_engine.checkpoints(case.thread_id)

    def list_review_queue(self) -> list[PatientCase]:
        return [case for case in self.case_repository.list_all() if case.status == "awaiting_review"]

    def export_report(self, case_id: str, file_format: str) -> tuple[str, str]:
        report = self.report_repository.get(case_id)
        if not report:
            raise KeyError(case_id)
        if file_format == "txt":
            return "text/plain; charset=utf-8", self.report_renderer.render_text(report)
        if file_format == "pdf":
            content = self.report_renderer.render_pdf(report)
            return "application/pdf", content
        raise ValueError(f"Unsupported format: {file_format}")

    def _sync_case_artifacts(self, case: PatientCase, user: UserContext) -> None:
        snapshot = self.workflow_engine.get_state(case.thread_id)
        values = snapshot.values
        workflow_summary = self.workflow_engine.summarize(case.thread_id)
        case.latest_checkpoint_id = workflow_summary.latest_checkpoint_id
        case.review_required = workflow_summary.waiting_for_review or bool(values.get("requires_human_review"))
        if workflow_summary.waiting_for_review:
            case.status = "awaiting_review"
        else:
            final_status = values.get("final_status")
            if final_status in {"completed", "rejected"}:
                case.status = final_status
        case.last_error = None
        if values.get("review_decision") is not None:
            case.review_decision = ReviewDecision(
                approved=bool(values.get("review_decision")),
                reviewer_id=str(values.get("reviewer_id", "reviewer")),
                reviewer_role=str(values.get("reviewer_role", "clinician")),
                notes=str(values.get("reviewer_notes", "")).strip() or None,
            )
        self.case_repository.save(case)

        reasoning = self._build_reasoning_trace(case.case_id, values)
        self.reasoning_repository.save(reasoning)

        if values.get("final_status") in {"completed", "rejected"}:
            report = self._build_report(case, reasoning, values)
            self.report_repository.save(report)
            self.audit_repository.log(
                AuditEvent(
                    actor_id="cdsa-engine",
                    actor_role="system",
                    action="ai.output.generated",
                    resource_type="case",
                    resource_id=case.case_id,
                    detail={
                        "report_url": report.download_url or "",
                        "status": case.status,
                    },
                )
            )
            self.audit_repository.log(
                AuditEvent(
                    actor_id=user.user_id,
                    actor_role=user.role,
                    action="analysis.completed"
                    if case.status == "completed"
                    else "analysis.rejected",
                    resource_type="case",
                    resource_id=case.case_id,
                    detail={"diagnosis_count": str(len(report.ranked_diagnoses))},
                )
            )
        elif case.status == "awaiting_review":
            self.audit_repository.log(
                AuditEvent(
                    actor_id="cdsa-engine",
                    actor_role="system",
                    action="analysis.awaiting_review",
                    resource_type="case",
                    resource_id=case.case_id,
                    detail={"checkpoint_id": case.latest_checkpoint_id or ""},
                )
            )

    def _build_reasoning_trace(self, case_id: str, values: dict) -> ReasoningTrace:
        evidence = [EvidenceCitation.model_validate(item) for item in values.get("evidence", [])]
        opinions = [
            SpecialistOpinion.model_validate(item) for item in values.get("specialist_opinions", [])
        ]
        safety = SafetyValidationResult.model_validate(values.get("safety_result", {}))
        return ReasoningTrace(
            case_id=case_id,
            retrieval_query=str(values.get("retrieval_query", "")),
            evidence=evidence,
            specialist_opinions=opinions,
            aggregation_summary=str(values.get("reasoning_summary", "")),
            safety_result=safety,
            execution_log=list(values.get("execution_log", [])),
        )

    def _build_report(self, case: PatientCase, reasoning: ReasoningTrace, values: dict) -> DiagnosticReport:
        diagnoses = [DiagnosisCandidate.model_validate(item) for item in values.get("ranked_diagnoses", [])]
        safety = SafetyValidationResult.model_validate(values.get("safety_result", {}))
        return DiagnosticReport(
            case_id=case.case_id,
            summary=str(values.get("summary", "No diagnosis generated.")),
            ranked_diagnoses=diagnoses,
            recommended_tests=list(values.get("recommended_tests", [])),
            evidence=reasoning.evidence,
            reasoning_summary=reasoning.aggregation_summary,
            safety=safety,
            disclaimer=self.settings.disclaimer,
            download_url=f"/cases/{case.case_id}/report?format=pdf",
            review_decision=case.review_decision,
        )

    def _get_case(self, case_id: str) -> PatientCase:
        case = self.case_repository.get(case_id)
        if not case:
            raise KeyError(case_id)
        return case
