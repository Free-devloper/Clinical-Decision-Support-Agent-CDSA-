from __future__ import annotations

from contextlib import ExitStack
import operator
from collections import defaultdict
from typing import Any

from typing_extensions import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, StateSnapshot, interrupt

from app.config import Settings
from app.models import (
    ClinicalQuery,
    DiagnosisCandidate,
    EvidenceCitation,
    NormalizedPatientRecord,
    PatientCase,
    ReviewDecision,
    SafetyValidationResult,
    SpecialistOpinion,
    WorkflowCheckpoint,
    WorkflowInterrupt,
    WorkflowSummary,
)
from app.services.agents import SpecialistAgentSuite
from app.services.rag import LiteratureRetriever
from app.services.routing import ClinicalQueryRouter
from app.services.safety import SafetyValidator


class CDSAState(TypedDict, total=False):
    case_id: str
    patient_id: str
    symptoms: list[str]
    clinical_notes: str
    patient_record: dict[str, Any]
    routed_specialties: list[str]
    retrieval_hints: list[str]
    retrieval_query: str
    evidence: list[dict[str, Any]]
    specialist_opinions: list[dict[str, Any]]
    ranked_diagnoses: list[dict[str, Any]]
    recommended_tests: list[str]
    summary: str
    reasoning_summary: str
    safety_result: dict[str, Any]
    requires_human_review: bool
    review_decision: bool | None
    reviewer_notes: str
    reviewer_id: str
    reviewer_role: str
    final_status: str
    execution_log: Annotated[list[str], operator.add]


class LangGraphWorkflowEngine:
    def __init__(
        self,
        settings: Settings,
        retriever: LiteratureRetriever,
        agents: SpecialistAgentSuite,
        router: ClinicalQueryRouter,
        safety_validator: SafetyValidator,
    ) -> None:
        self.settings = settings
        self.retriever = retriever
        self.agents = agents
        self.router = router
        self.safety_validator = safety_validator
        self._resource_stack = ExitStack()
        self.checkpointer = self._build_checkpointer()
        self.graph = self._build_graph()

    def _build_checkpointer(self):
        if self.settings.checkpoint_backend == "postgres" and self.settings.database_url:
            conn_string = self.settings.database_url.replace("postgresql+psycopg://", "postgresql://")
            saver = self._resource_stack.enter_context(
                PostgresSaver.from_conn_string(conn_string)
            )
            saver.setup()
            return saver
        return InMemorySaver()

    def _build_graph(self):
        workflow = StateGraph(CDSAState)
        workflow.add_node("route_query", self._route_query)
        workflow.add_node("retrieve_evidence", self._retrieve_evidence)
        workflow.add_node("specialist_review", self._specialist_review)
        workflow.add_node("synthesize", self._synthesize)
        workflow.add_node("safety_gate", self._safety_gate)
        workflow.add_node("human_review", self._human_review)
        workflow.add_node("finalize", self._finalize)
        workflow.add_edge(START, "route_query")
        workflow.add_edge("route_query", "retrieve_evidence")
        workflow.add_edge("retrieve_evidence", "specialist_review")
        workflow.add_edge("specialist_review", "synthesize")
        workflow.add_edge("synthesize", "safety_gate")
        workflow.add_conditional_edges(
            "safety_gate",
            self._route_after_safety,
            {"human_review": "human_review", "finalize": "finalize"},
        )
        workflow.add_edge("human_review", "finalize")
        workflow.add_edge("finalize", END)
        return workflow.compile(checkpointer=self.checkpointer, name="cdsa_workflow")

    def initial_state_for_case(self, case: PatientCase) -> CDSAState:
        return CDSAState(
            case_id=case.case_id,
            patient_id=case.patient_id,
            symptoms=case.query.symptoms,
            clinical_notes=case.query.clinical_notes,
            patient_record=case.normalized_record.model_dump(mode="json") if case.normalized_record else {},
            execution_log=["Workflow started"],
        )

    def close(self) -> None:
        self._resource_stack.close()

    def invoke(self, case: PatientCase) -> dict[str, Any]:
        return self.graph.invoke(
            self.initial_state_for_case(case),
            config=self._config(case.thread_id),
        )

    def resume(self, case: PatientCase, decision: ReviewDecision) -> dict[str, Any]:
        return self.graph.invoke(
            Command(
                resume={
                    "approved": decision.approved,
                    "reviewer_notes": decision.notes or "",
                    "reviewer_id": decision.reviewer_id,
                    "reviewer_role": decision.reviewer_role,
                }
            ),
            config=self._config(case.thread_id),
        )

    def get_state(self, thread_id: str) -> StateSnapshot:
        return self.graph.get_state(self._config(thread_id))

    def get_history(self, thread_id: str) -> list[StateSnapshot]:
        return list(self.graph.get_state_history(self._config(thread_id)))

    def summarize(self, thread_id: str) -> WorkflowSummary:
        history = self.get_history(thread_id)
        if not history:
            return WorkflowSummary(thread_id=thread_id)
        latest = history[0]
        return WorkflowSummary(
            thread_id=thread_id,
            latest_checkpoint_id=latest.config.get("configurable", {}).get("checkpoint_id"),
            checkpoint_count=len(history),
            next_nodes=list(latest.next),
            interrupted=bool(latest.interrupts),
            waiting_for_review=bool(latest.interrupts) and "human_review" in latest.next,
        )

    def checkpoints(self, thread_id: str) -> list[WorkflowCheckpoint]:
        snapshots = self.get_history(thread_id)
        checkpoints: list[WorkflowCheckpoint] = []
        for snapshot in snapshots:
            config = snapshot.config.get("configurable", {})
            checkpoints.append(
                WorkflowCheckpoint(
                    checkpoint_id=config.get("checkpoint_id", ""),
                    created_at=self._parse_created_at(snapshot.created_at),
                    next_nodes=list(snapshot.next),
                    interrupts=[
                        WorkflowInterrupt(interrupt_id=item.id, payload=dict(item.value))
                        for item in snapshot.interrupts
                    ],
                    step=int(snapshot.metadata.get("step", 0)),
                    source=str(snapshot.metadata.get("source", "loop")),
                    values_preview=self._preview(snapshot.values),
                )
            )
        return checkpoints

    def checkpoint_state_values(self, thread_id: str, checkpoint_id: str | None) -> dict[str, Any]:
        history = self.get_history(thread_id)
        if not history:
            return {}
        if checkpoint_id is None:
            return dict(history[0].values)
        for snapshot in history:
            current = snapshot.config.get("configurable", {}).get("checkpoint_id")
            if current == checkpoint_id:
                return dict(snapshot.values)
        raise KeyError(checkpoint_id)

    def checkpoint_count(self, thread_id: str) -> int:
        return len(self.get_history(thread_id))

    def _config(self, thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    def _route_query(self, state: CDSAState) -> CDSAState:
        patient_record = NormalizedPatientRecord.model_validate(state["patient_record"])
        specialties, hints = self.router.select(
            state.get("symptoms", []),
            state.get("clinical_notes", ""),
            patient_record,
        )
        return CDSAState(
            routed_specialties=specialties,
            retrieval_hints=hints,
            execution_log=[
                f"Routed query to {', '.join(specialties)} with {len(hints)} retrieval hints"
            ],
        )

    def _retrieve_evidence(self, state: CDSAState) -> CDSAState:
        patient_record = NormalizedPatientRecord.model_validate(state["patient_record"])
        retrieval_query = " ".join(
            state.get("symptoms", [])
            + [state.get("clinical_notes", "")]
            + state.get("retrieval_hints", [])
        ).strip()
        evidence = self.retriever.search(retrieval_query, patient_record)
        return CDSAState(
            retrieval_query=retrieval_query,
            evidence=[item.model_dump(mode="json") for item in evidence],
            execution_log=[f"Retrieved {len(evidence)} literature citations"],
        )

    def _specialist_review(self, state: CDSAState) -> CDSAState:
        patient_record = NormalizedPatientRecord.model_validate(state["patient_record"])
        evidence = [EvidenceCitation.model_validate(item) for item in state.get("evidence", [])]
        opinions = self.agents.analyze(
            state.get("symptoms", []),
            state.get("clinical_notes", ""),
            patient_record,
            evidence,
            specialties=state.get("routed_specialties", []),
        )
        return CDSAState(
            specialist_opinions=[item.model_dump(mode="json") for item in opinions],
            execution_log=[
                f"Completed specialist analysis with {len(opinions)} agents: "
                + ", ".join(state.get("routed_specialties", []))
            ],
        )

    def _synthesize(self, state: CDSAState) -> CDSAState:
        opinions = [SpecialistOpinion.model_validate(item) for item in state.get("specialist_opinions", [])]
        ranked = self._aggregate_diagnoses(opinions)
        recommended_tests = self._merge_tests(opinions)
        summary = ranked[0].rationale if ranked else "No diagnosis generated."
        reasoning_summary = self._compose_reasoning_summary(opinions, None)
        return CDSAState(
            ranked_diagnoses=[item.model_dump(mode="json") for item in ranked],
            recommended_tests=recommended_tests,
            summary=summary,
            reasoning_summary=reasoning_summary,
            execution_log=[f"Synthesized {len(ranked)} diagnosis candidates"],
        )

    def _safety_gate(self, state: CDSAState) -> CDSAState:
        case = PatientCase(
            case_id=state["case_id"],
            patient_id=state["patient_id"],
            submitted_by="workflow",
            query=ClinicalQuery(
                symptoms=state.get("symptoms", []),
                clinical_notes=state.get("clinical_notes", ""),
            ),
            normalized_record=NormalizedPatientRecord.model_validate(state["patient_record"]),
        )
        diagnoses = [DiagnosisCandidate.model_validate(item) for item in state.get("ranked_diagnoses", [])]
        safety = self.safety_validator.validate(case, diagnoses)
        requires_human_review = (
            safety.low_confidence
            or not safety.approved
            or any("high-risk" in warning.lower() for warning in safety.warnings)
        )
        reasoning_summary = self._compose_reasoning_summary(
            [SpecialistOpinion.model_validate(item) for item in state.get("specialist_opinions", [])],
            safety,
        )
        return CDSAState(
            safety_result=safety.model_dump(mode="json"),
            requires_human_review=requires_human_review,
            reasoning_summary=reasoning_summary,
            execution_log=[
                "Safety gate triggered human review"
                if requires_human_review
                else "Safety gate auto-approved the workflow"
            ],
        )

    def _human_review(self, state: CDSAState) -> CDSAState:
        safety = SafetyValidationResult.model_validate(state.get("safety_result", {}))
        primary = state.get("ranked_diagnoses") or [{}]
        primary_label = primary[0].get("label", "No diagnosis")
        decision = interrupt(
            {
                "case_id": state["case_id"],
                "summary": state.get("summary", ""),
                "primary_diagnosis": primary_label,
                "warnings": safety.warnings,
                "recommended_action": "Approve or reject the AI-generated report.",
            }
        )
        approved = bool(decision.get("approved"))
        notes = str(decision.get("reviewer_notes", "")).strip()
        reviewer_id = str(decision.get("reviewer_id", "reviewer"))
        reviewer_role = str(decision.get("reviewer_role", "clinician"))
        return CDSAState(
            review_decision=approved,
            reviewer_notes=notes,
            reviewer_id=reviewer_id,
            reviewer_role=reviewer_role,
            execution_log=[
                f"Human review {'approved' if approved else 'rejected'} the report"
            ],
        )

    def _finalize(self, state: CDSAState) -> CDSAState:
        safety = SafetyValidationResult.model_validate(state.get("safety_result", {}))
        summary = state.get("summary", "No diagnosis generated.")
        final_status = "completed"
        if state.get("review_decision") is False:
            final_status = "rejected"
            safety.approved = False
            safety.warnings.append("Human reviewer rejected the automated recommendation for release.")
            summary = "Human reviewer rejected the current automated recommendation. Further workup is required."
        return CDSAState(
            final_status=final_status,
            safety_result=safety.model_dump(mode="json"),
            summary=summary,
            execution_log=[f"Workflow finalized with status '{final_status}'"],
        )

    def _route_after_safety(self, state: CDSAState) -> str:
        return "human_review" if state.get("requires_human_review") else "finalize"

    @staticmethod
    def _aggregate_diagnoses(opinions: list[SpecialistOpinion]) -> list[DiagnosisCandidate]:
        grouped: dict[str, dict[str, object]] = defaultdict(
            lambda: {"scores": [], "rationales": [], "citations": []}
        )
        for opinion in opinions:
            for diagnosis in opinion.ranked_diagnoses:
                slot = grouped[diagnosis.label]
                slot["scores"].append(diagnosis.confidence)
                slot["rationales"].append(diagnosis.rationale)
                slot["citations"].extend(diagnosis.citations)

        aggregated = [
            DiagnosisCandidate(
                label=label,
                confidence=sum(slot["scores"]) / len(slot["scores"]),
                rationale=" ".join(dict.fromkeys(slot["rationales"])),
                citations=list(
                    {citation.citation_id: citation for citation in slot["citations"]}.values()
                ),
            )
            for label, slot in grouped.items()
        ]
        aggregated.sort(key=lambda item: item.confidence, reverse=True)
        return aggregated[:5]

    @staticmethod
    def _merge_tests(opinions: list[SpecialistOpinion]) -> list[str]:
        merged: set[str] = set()
        for opinion in opinions:
            merged.update(opinion.recommended_tests)
        return sorted(merged)

    @staticmethod
    def _compose_reasoning_summary(
        opinions: list[SpecialistOpinion],
        safety: SafetyValidationResult | None,
    ) -> str:
        fragments = [f"{opinion.specialty}: {opinion.summary}" for opinion in opinions if opinion.summary]
        if safety and safety.warnings:
            fragments.append("Safety: " + " ".join(safety.warnings))
        return " | ".join(fragments)

    @staticmethod
    def _parse_created_at(value: str | None) -> Any:
        if not value:
            return None
        return value if not isinstance(value, str) else value

    @staticmethod
    def _preview(values: dict[str, Any]) -> dict[str, Any]:
        preview: dict[str, Any] = {
            "summary": values.get("summary"),
            "requires_human_review": values.get("requires_human_review"),
            "final_status": values.get("final_status"),
            "retrieval_query": values.get("retrieval_query"),
        }
        if values.get("ranked_diagnoses"):
            preview["top_diagnosis"] = values["ranked_diagnoses"][0].get("label")
        return {key: value for key, value in preview.items() if value not in (None, "", [])}
