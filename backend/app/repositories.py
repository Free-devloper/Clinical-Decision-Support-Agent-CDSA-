from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import JSON, Boolean, DateTime, String, create_engine, desc, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models import AuditEvent, DiagnosticReport, PatientCase, ReasoningTrace


@dataclass
class InMemoryStore:
    cases: dict[str, PatientCase] = field(default_factory=dict)
    reports: dict[str, DiagnosticReport] = field(default_factory=dict)
    reasoning: dict[str, ReasoningTrace] = field(default_factory=dict)
    audit_events: list[AuditEvent] = field(default_factory=list)


class Base(DeclarativeBase):
    pass


class CaseRecord(Base):
    __tablename__ = "cases"

    case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    parent_case_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    patient_id: Mapped[str] = mapped_column(String(64), index=True)
    submitted_by: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), index=True)
    latest_checkpoint_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_required: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSON)


class ReportRecord(Base):
    __tablename__ = "reports"

    case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    generated_at: Mapped[object] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSON)


class ReasoningRecord(Base):
    __tablename__ = "reasoning"

    case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)


class AuditRecord(Base):
    __tablename__ = "audit_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    occurred_at: Mapped[object] = mapped_column(DateTime(timezone=True), index=True)
    actor_id: Mapped[str] = mapped_column(String(128), index=True)
    actor_role: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(128), index=True)
    resource_type: Mapped[str] = mapped_column(String(64), index=True)
    resource_id: Mapped[str] = mapped_column(String(64), index=True)
    detail: Mapped[dict] = mapped_column(JSON)


class SQLStorage:
    def __init__(self, database_url: str, echo: bool = False) -> None:
        engine_kwargs = {"future": True, "echo": echo}
        if database_url.startswith("sqlite") and ":memory:" in database_url:
            engine_kwargs["connect_args"] = {"check_same_thread": False}
            engine_kwargs["poolclass"] = StaticPool
        self.engine = create_engine(database_url, **engine_kwargs)
        self.session_factory = sessionmaker(self.engine, expire_on_commit=False, future=True)
        Base.metadata.create_all(self.engine)

    def session(self) -> Session:
        return self.session_factory()


@dataclass
class RepositoryBundle:
    case_repository: "CaseRepository | SQLCaseRepository"
    report_repository: "ReportRepository | SQLReportRepository"
    reasoning_repository: "ReasoningRepository | SQLReasoningRepository"
    audit_repository: "AuditRepository | SQLAuditRepository"
    store: InMemoryStore | None = None
    sql_storage: SQLStorage | None = None


class CaseRepository:
    def __init__(self, store: InMemoryStore) -> None:
        self.store = store

    def save(self, case: PatientCase) -> PatientCase:
        self.store.cases[case.case_id] = case
        return case

    def get(self, case_id: str) -> PatientCase | None:
        return self.store.cases.get(case_id)

    def list_all(self) -> list[PatientCase]:
        return list(self.store.cases.values())


class ReportRepository:
    def __init__(self, store: InMemoryStore) -> None:
        self.store = store

    def save(self, report: DiagnosticReport) -> DiagnosticReport:
        self.store.reports[report.case_id] = report
        return report

    def get(self, case_id: str) -> DiagnosticReport | None:
        return self.store.reports.get(case_id)


class ReasoningRepository:
    def __init__(self, store: InMemoryStore) -> None:
        self.store = store

    def save(self, trace: ReasoningTrace) -> ReasoningTrace:
        self.store.reasoning[trace.case_id] = trace
        return trace

    def get(self, case_id: str) -> ReasoningTrace | None:
        return self.store.reasoning.get(case_id)


class AuditRepository:
    def __init__(self, store: InMemoryStore) -> None:
        self.store = store

    def log(self, event: AuditEvent) -> AuditEvent:
        self.store.audit_events.append(event)
        return event

    def query(
        self,
        case_id: str | None = None,
        user_id: str | None = None,
        action: str | None = None,
        limit: int = 100,
    ) -> list[AuditEvent]:
        events = self.store.audit_events
        if case_id:
            events = [event for event in events if event.resource_id == case_id]
        if user_id:
            events = [event for event in events if event.actor_id == user_id]
        if action:
            events = [event for event in events if event.action == action]
        return list(reversed(events[-limit:]))


class SQLCaseRepository:
    def __init__(self, storage: SQLStorage) -> None:
        self.storage = storage

    def save(self, case: PatientCase) -> PatientCase:
        payload = case.model_dump(mode="json")
        with self.storage.session() as session:
            record = session.get(CaseRecord, case.case_id)
            if record is None:
                record = CaseRecord(
                    case_id=case.case_id,
                    thread_id=case.thread_id,
                    parent_case_id=case.parent_case_id,
                    patient_id=case.patient_id,
                    submitted_by=case.submitted_by,
                    status=case.status,
                    latest_checkpoint_id=case.latest_checkpoint_id,
                    review_required=case.review_required,
                    created_at=case.created_at,
                    payload=payload,
                )
                session.add(record)
            else:
                record.thread_id = case.thread_id
                record.parent_case_id = case.parent_case_id
                record.patient_id = case.patient_id
                record.submitted_by = case.submitted_by
                record.status = case.status
                record.latest_checkpoint_id = case.latest_checkpoint_id
                record.review_required = case.review_required
                record.created_at = case.created_at
                record.payload = payload
            session.commit()
        return case

    def get(self, case_id: str) -> PatientCase | None:
        with self.storage.session() as session:
            record = session.get(CaseRecord, case_id)
            if record is None:
                return None
            return PatientCase.model_validate(record.payload)

    def list_all(self) -> list[PatientCase]:
        with self.storage.session() as session:
            records = session.scalars(select(CaseRecord).order_by(CaseRecord.created_at)).all()
            return [PatientCase.model_validate(record.payload) for record in records]


class SQLReportRepository:
    def __init__(self, storage: SQLStorage) -> None:
        self.storage = storage

    def save(self, report: DiagnosticReport) -> DiagnosticReport:
        payload = report.model_dump(mode="json")
        with self.storage.session() as session:
            record = session.get(ReportRecord, report.case_id)
            if record is None:
                record = ReportRecord(
                    case_id=report.case_id,
                    generated_at=report.generated_at,
                    payload=payload,
                )
                session.add(record)
            else:
                record.generated_at = report.generated_at
                record.payload = payload
            session.commit()
        return report

    def get(self, case_id: str) -> DiagnosticReport | None:
        with self.storage.session() as session:
            record = session.get(ReportRecord, case_id)
            if record is None:
                return None
            return DiagnosticReport.model_validate(record.payload)


class SQLReasoningRepository:
    def __init__(self, storage: SQLStorage) -> None:
        self.storage = storage

    def save(self, trace: ReasoningTrace) -> ReasoningTrace:
        payload = trace.model_dump(mode="json")
        with self.storage.session() as session:
            record = session.get(ReasoningRecord, trace.case_id)
            if record is None:
                record = ReasoningRecord(case_id=trace.case_id, payload=payload)
                session.add(record)
            else:
                record.payload = payload
            session.commit()
        return trace

    def get(self, case_id: str) -> ReasoningTrace | None:
        with self.storage.session() as session:
            record = session.get(ReasoningRecord, case_id)
            if record is None:
                return None
            return ReasoningTrace.model_validate(record.payload)


class SQLAuditRepository:
    def __init__(self, storage: SQLStorage) -> None:
        self.storage = storage

    def log(self, event: AuditEvent) -> AuditEvent:
        with self.storage.session() as session:
            record = AuditRecord(
                event_id=event.event_id,
                occurred_at=event.occurred_at,
                actor_id=event.actor_id,
                actor_role=event.actor_role,
                action=event.action,
                resource_type=event.resource_type,
                resource_id=event.resource_id,
                detail=event.detail,
            )
            session.merge(record)
            session.commit()
        return event

    def query(
        self,
        case_id: str | None = None,
        user_id: str | None = None,
        action: str | None = None,
        limit: int = 100,
    ) -> list[AuditEvent]:
        stmt = select(AuditRecord).order_by(desc(AuditRecord.occurred_at)).limit(limit)
        if case_id:
            stmt = stmt.where(AuditRecord.resource_id == case_id)
        if user_id:
            stmt = stmt.where(AuditRecord.actor_id == user_id)
        if action:
            stmt = stmt.where(AuditRecord.action == action)
        with self.storage.session() as session:
            records = session.scalars(stmt).all()
            return [
                AuditEvent(
                    event_id=record.event_id,
                    occurred_at=record.occurred_at,
                    actor_id=record.actor_id,
                    actor_role=record.actor_role,
                    action=record.action,
                    resource_type=record.resource_type,
                    resource_id=record.resource_id,
                    detail=record.detail,
                )
                for record in records
            ]


def build_repository_bundle(settings: Settings) -> RepositoryBundle:
    if settings.storage_backend == "postgres" and settings.database_url:
        storage = SQLStorage(settings.database_url, echo=settings.postgres_echo)
        return RepositoryBundle(
            case_repository=SQLCaseRepository(storage),
            report_repository=SQLReportRepository(storage),
            reasoning_repository=SQLReasoningRepository(storage),
            audit_repository=SQLAuditRepository(storage),
            sql_storage=storage,
        )

    store = InMemoryStore()
    return RepositoryBundle(
        case_repository=CaseRepository(store),
        report_repository=ReportRepository(store),
        reasoning_repository=ReasoningRepository(store),
        audit_repository=AuditRepository(store),
        store=store,
    )
