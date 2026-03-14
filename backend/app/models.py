from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UserContext(BaseModel):
    user_id: str
    role: Literal["clinician", "admin"]
    display_name: str | None = None


class ClinicalQuery(BaseModel):
    symptoms: list[str] = Field(default_factory=list)
    clinical_notes: str


class NormalizedPatientRecord(BaseModel):
    patient_id: str
    demographics: dict[str, str] = Field(default_factory=dict)
    medical_history: list[str] = Field(default_factory=list)
    labs: dict[str, str] = Field(default_factory=dict)
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)


class EvidenceCitation(BaseModel):
    citation_id: str = Field(default_factory=lambda: str(uuid4()))
    title: str
    source: str
    excerpt: str
    url: str | None = None
    score: float = 0.0


class DiagnosisCandidate(BaseModel):
    label: str
    confidence: float
    rationale: str
    citations: list[EvidenceCitation] = Field(default_factory=list)


class SpecialistOpinion(BaseModel):
    specialty: str
    summary: str
    ranked_diagnoses: list[DiagnosisCandidate] = Field(default_factory=list)
    recommended_tests: list[str] = Field(default_factory=list)
    citations: list[EvidenceCitation] = Field(default_factory=list)


class SafetyValidationResult(BaseModel):
    approved: bool
    low_confidence: bool
    unsupported_claims: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class WorkflowInterrupt(BaseModel):
    interrupt_id: str
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkflowCheckpoint(BaseModel):
    checkpoint_id: str
    created_at: datetime
    next_nodes: list[str] = Field(default_factory=list)
    interrupts: list[WorkflowInterrupt] = Field(default_factory=list)
    step: int = 0
    source: str = "loop"
    values_preview: dict[str, Any] = Field(default_factory=dict)


class WorkflowSummary(BaseModel):
    thread_id: str
    latest_checkpoint_id: str | None = None
    checkpoint_count: int = 0
    next_nodes: list[str] = Field(default_factory=list)
    interrupted: bool = False
    waiting_for_review: bool = False


class ReviewDecision(BaseModel):
    approved: bool
    reviewer_id: str
    reviewer_role: str
    notes: str | None = None
    decided_at: datetime = Field(default_factory=utc_now)


class ReasoningTrace(BaseModel):
    case_id: str
    retrieval_query: str
    evidence: list[EvidenceCitation] = Field(default_factory=list)
    specialist_opinions: list[SpecialistOpinion] = Field(default_factory=list)
    aggregation_summary: str
    safety_result: SafetyValidationResult
    execution_log: list[str] = Field(default_factory=list)


class DiagnosticReport(BaseModel):
    case_id: str
    summary: str
    ranked_diagnoses: list[DiagnosisCandidate] = Field(default_factory=list)
    recommended_tests: list[str] = Field(default_factory=list)
    evidence: list[EvidenceCitation] = Field(default_factory=list)
    reasoning_summary: str
    safety: SafetyValidationResult
    disclaimer: str
    generated_at: datetime = Field(default_factory=utc_now)
    download_url: str | None = None
    review_decision: ReviewDecision | None = None


class PatientCase(BaseModel):
    case_id: str = Field(default_factory=lambda: str(uuid4()))
    thread_id: str = Field(default_factory=lambda: str(uuid4()))
    parent_case_id: str | None = None
    patient_id: str
    submitted_by: str
    created_at: datetime = Field(default_factory=utc_now)
    status: Literal["created", "running", "awaiting_review", "completed", "failed", "rejected"] = "created"
    query: ClinicalQuery
    normalized_record: NormalizedPatientRecord | None = None
    last_error: str | None = None
    latest_checkpoint_id: str | None = None
    review_required: bool = False
    review_decision: ReviewDecision | None = None


class AuditEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    occurred_at: datetime = Field(default_factory=utc_now)
    actor_id: str
    actor_role: str
    action: str
    resource_type: str
    resource_id: str
    detail: dict[str, str] = Field(default_factory=dict)


class CaseCreateRequest(BaseModel):
    patient_id: str
    symptoms: list[str] = Field(default_factory=list)
    clinical_notes: str


class AnalysisResumeRequest(BaseModel):
    approved: bool
    reviewer_notes: str | None = None


class CaseForkRequest(BaseModel):
    checkpoint_id: str | None = None
    clinical_notes_override: str | None = None


class CaseResponse(BaseModel):
    case: PatientCase
    report_available: bool
    reasoning_available: bool
    workflow: WorkflowSummary | None = None


class AnalysisAcceptedResponse(BaseModel):
    case_id: str
    status: str


class ReportEnvelope(BaseModel):
    report: DiagnosticReport
    download_format: Literal["pdf", "txt"]
    download_content_type: str
    download_body: str


class ForkResponse(BaseModel):
    source_case_id: str
    forked_case: PatientCase
    workflow: WorkflowSummary | None = None


class MetricsSnapshot(BaseModel):
    total_cases: int
    completed_cases: int
    failed_cases: int
    awaiting_review_cases: int
    audit_events: int
    workflow_checkpoints: int
    generated_at: datetime = Field(default_factory=utc_now)
