import {
  startTransition,
  useDeferredValue,
  useEffect,
  useState,
} from "react";

import {
  analyzeCase,
  createCase,
  forkCase,
  getCase,
  getCheckpoints,
  getReasoning,
  getReport,
  getWorkflow,
  reviewCase,
} from "./api";
import type {
  CaseResponse,
  ReasoningTrace,
  ReportEnvelope,
  WorkflowCheckpoint,
  WorkflowSummary,
} from "./types";

const defaultToken = "dev:clinician-1:clinician";
const sampleCases = {
  respiratory: {
    patientId: "patient-003",
    symptoms: "fever, cough, dyspnea",
    notes: "Patient has fever, productive cough, raised CRP, and oxygen saturation at 92%.",
  },
  reviewGate: {
    patientId: "patient-002",
    symptoms: "chest pain, dizziness",
    notes: "Patient is on warfarin and aspirin with elevated troponin and possible ACS.",
  },
};

type LoadState = "idle" | "submitting" | "refreshing" | "reviewing" | "forking";

export default function App() {
  const [token, setToken] = useState(defaultToken);
  const [patientId, setPatientId] = useState(sampleCases.respiratory.patientId);
  const [symptoms, setSymptoms] = useState(sampleCases.respiratory.symptoms);
  const [clinicalNotes, setClinicalNotes] = useState(sampleCases.respiratory.notes);
  const [reviewerNotes, setReviewerNotes] = useState("Looks appropriate for clinician release.");
  const [forkNotes, setForkNotes] = useState("Forked exploration with updated clinical notes.");
  const [caseResponse, setCaseResponse] = useState<CaseResponse | null>(null);
  const [workflow, setWorkflow] = useState<WorkflowSummary | null>(null);
  const [checkpoints, setCheckpoints] = useState<WorkflowCheckpoint[]>([]);
  const [selectedCheckpointId, setSelectedCheckpointId] = useState("");
  const [reportEnvelope, setReportEnvelope] = useState<ReportEnvelope | null>(null);
  const [reasoningTrace, setReasoningTrace] = useState<ReasoningTrace | null>(null);
  const [loadState, setLoadState] = useState<LoadState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const currentCase = caseResponse?.case ?? null;
  const deferredCheckpoints = useDeferredValue(checkpoints);

  const activeCheckpointId = selectedCheckpointId || deferredCheckpoints[0]?.checkpoint_id || "";
  const currentStatus = currentCase?.status ?? "idle";
  const isBusy = loadState !== "idle";

  const topDiagnosis = reportEnvelope?.report.ranked_diagnoses[0]?.label ?? "No diagnosis yet";

  useEffect(() => {
    if (!currentCase?.case_id || currentCase.status !== "running") {
      return;
    }

    const intervalId = window.setInterval(() => {
      void refreshCaseArtifacts(currentCase.case_id, true);
    }, 1200);

    return () => window.clearInterval(intervalId);
  }, [currentCase?.case_id, currentCase?.status, token]);

  async function refreshCaseArtifacts(caseId: string, silent = false) {
    if (!silent) {
      setLoadState("refreshing");
    }
    try {
      const [latestCase, latestWorkflow, latestCheckpoints] = await Promise.all([
        getCase(token, caseId),
        getWorkflow(token, caseId),
        getCheckpoints(token, caseId),
      ]);

      const fetches: Promise<[ReportEnvelope | null, ReasoningTrace | null]> = Promise.all([
        latestCase.report_available ? getReport(token, caseId, "txt") : Promise.resolve(null),
        latestCase.reasoning_available ? getReasoning(token, caseId) : Promise.resolve(null),
      ]);

      const [latestReport, latestReasoning] = await fetches;
      startTransition(() => {
        setCaseResponse(latestCase);
        setWorkflow(latestWorkflow);
        setCheckpoints(latestCheckpoints);
        setSelectedCheckpointId((current) => current || latestCheckpoints[0]?.checkpoint_id || "");
        setReportEnvelope(latestReport);
        setReasoningTrace(latestReasoning);
      });
    } catch (refreshError) {
      setError((refreshError as Error).message);
    } finally {
      if (!silent) {
        setLoadState("idle");
      }
    }
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoadState("submitting");
    setError(null);
    setNotice(null);
    setReportEnvelope(null);
    setReasoningTrace(null);
    setWorkflow(null);
    setCheckpoints([]);
    setSelectedCheckpointId("");

    try {
      const createdCase = await createCase(token, {
        patient_id: patientId,
        symptoms: symptoms.split(",").map((item) => item.trim()).filter(Boolean),
        clinical_notes: clinicalNotes,
      });
      setCaseResponse(createdCase);
      await analyzeCase(token, createdCase.case.case_id);
      await refreshCaseArtifacts(createdCase.case.case_id, true);
      setNotice("Workflow launched successfully.");
    } catch (submitError) {
      setError((submitError as Error).message);
    } finally {
      setLoadState("idle");
    }
  }

  async function handleReview(approved: boolean) {
    if (!currentCase) {
      return;
    }
    setLoadState("reviewing");
    setError(null);
    try {
      const updated = await reviewCase(token, currentCase.case_id, {
        approved,
        reviewer_notes: reviewerNotes,
      });
      setCaseResponse(updated);
      await refreshCaseArtifacts(currentCase.case_id, true);
      setNotice(approved ? "Human review approved the report." : "Human review rejected the current report.");
    } catch (reviewError) {
      setError((reviewError as Error).message);
    } finally {
      setLoadState("idle");
    }
  }

  async function handleFork() {
    if (!currentCase) {
      return;
    }
    setLoadState("forking");
    setError(null);
    try {
      const forked = await forkCase(token, currentCase.case_id, {
        checkpoint_id: activeCheckpointId || undefined,
        clinical_notes_override: forkNotes,
      });
      const followUp = await getCase(token, forked.forked_case.case_id);
      startTransition(() => {
        setCaseResponse(followUp);
        setReportEnvelope(null);
        setReasoningTrace(null);
        setWorkflow(forked.workflow ?? null);
        setCheckpoints([]);
        setSelectedCheckpointId("");
      });
      setPatientId(forked.forked_case.patient_id);
      setSymptoms(forked.forked_case.query.symptoms.join(", "));
      setClinicalNotes(forked.forked_case.query.clinical_notes);
      setNotice("Created a forked case. Launch analysis when you are ready.");
    } catch (forkError) {
      setError((forkError as Error).message);
    } finally {
      setLoadState("idle");
    }
  }

  function loadSample(which: keyof typeof sampleCases) {
    const sample = sampleCases[which];
    setPatientId(sample.patientId);
    setSymptoms(sample.symptoms);
    setClinicalNotes(sample.notes);
  }

  return (
    <div className="shell">
      <aside className="hero-card">
        <p className="eyebrow">Advanced CDSA</p>
        <h1>LangGraph-style clinical workflow with review gates and forks.</h1>
        <p className="lede">
          This workspace now supports checkpointed reasoning, human-in-the-loop approvals, resumable
          threads, and time-travel style case forking.
        </p>

        <div className="hero-grid">
          <article>
            <span>Workflow engine</span>
            <strong>LangGraph checkpoints + interrupts</strong>
          </article>
          <article>
            <span>Safety mode</span>
            <strong>Automatic review gating for risky outputs</strong>
          </article>
          <article>
            <span>Advanced ops</span>
            <strong>Fork cases from any checkpoint</strong>
          </article>
        </div>

        <div className="quick-actions">
          <button type="button" className="ghost" onClick={() => loadSample("respiratory")}>
            Load auto-complete demo
          </button>
          <button type="button" className="ghost" onClick={() => loadSample("reviewGate")}>
            Load review-gate demo
          </button>
        </div>
      </aside>

      <main className="workspace">
        <section className="panel form-panel">
          <div className="panel-header">
            <div>
              <p className="eyebrow">Case Intake</p>
              <h2>Launch a workflow thread</h2>
            </div>
            <span className={`status-pill ${currentStatus}`}>{currentStatus}</span>
          </div>

          <form onSubmit={handleSubmit} className="intake-form">
            <label>
              Demo token
              <input value={token} onChange={(event) => setToken(event.target.value)} />
            </label>
            <label>
              Patient ID
              <input value={patientId} onChange={(event) => setPatientId(event.target.value)} />
            </label>
            <label>
              Symptoms
              <input value={symptoms} onChange={(event) => setSymptoms(event.target.value)} />
            </label>
            <label>
              Clinical notes
              <textarea rows={5} value={clinicalNotes} onChange={(event) => setClinicalNotes(event.target.value)} />
            </label>
            <button disabled={isBusy} type="submit">
              {loadState === "submitting" ? "Submitting..." : "Submit and analyze"}
            </button>
          </form>

          {notice ? <p className="notice-banner">{notice}</p> : null}
          {error ? <p className="error-banner">{error}</p> : null}
        </section>

        <section className="panel details-panel">
          <div className="panel-header">
            <div>
              <p className="eyebrow">Workflow Status</p>
              <h2>Thread, lineage, and checkpoints</h2>
            </div>
            {workflow?.thread_id ? <code>{workflow.thread_id}</code> : null}
          </div>

          {currentCase ? (
            <div className="case-grid">
              <article>
                <span>Case</span>
                <strong>{currentCase.case_id}</strong>
              </article>
              <article>
                <span>Parent case</span>
                <strong>{currentCase.parent_case_id ?? "Root thread"}</strong>
              </article>
              <article>
                <span>Workflow step</span>
                <strong>{workflow?.next_nodes.join(", ") || "Completed"}</strong>
              </article>
              <article>
                <span>Checkpoint count</span>
                <strong>{workflow?.checkpoint_count ?? 0}</strong>
              </article>
            </div>
          ) : (
            <p className="muted">Start a case to see workflow metadata and LangGraph checkpoints.</p>
          )}

          {workflow?.waiting_for_review ? (
            <div className="review-banner">
              <h3>Human review required</h3>
              <p>
                The workflow is paused at an interrupt because the safety gate flagged the case for manual
                confirmation.
              </p>
              <label>
                Reviewer notes
                <textarea
                  rows={3}
                  value={reviewerNotes}
                  onChange={(event) => setReviewerNotes(event.target.value)}
                />
              </label>
              <div className="action-row">
                <button type="button" disabled={isBusy} onClick={() => void handleReview(true)}>
                  Approve and resume
                </button>
                <button type="button" className="danger" disabled={isBusy} onClick={() => void handleReview(false)}>
                  Reject current output
                </button>
              </div>
            </div>
          ) : null}
        </section>

        <section className="panel report-panel">
          <div className="panel-header">
            <div>
              <p className="eyebrow">Diagnostic Report</p>
              <h2>{topDiagnosis}</h2>
            </div>
          </div>

          {reportEnvelope ? (
            <div className="report-stack">
              <p className="summary">{reportEnvelope.report.summary}</p>
              <div className="chip-row">
                {reportEnvelope.report.recommended_tests.map((test) => (
                  <span key={test} className="chip">
                    {test}
                  </span>
                ))}
              </div>
              <div className="diagnosis-list">
                {reportEnvelope.report.ranked_diagnoses.map((diagnosis) => (
                  <article key={diagnosis.label} className="diagnosis-card">
                    <div>
                      <h3>{diagnosis.label}</h3>
                      <p>{diagnosis.rationale}</p>
                    </div>
                    <strong>{Math.round(diagnosis.confidence * 100)}%</strong>
                  </article>
                ))}
              </div>
              <div className="safety-box">
                <h3>Safety review</h3>
                <p>{reportEnvelope.report.safety.approved ? "Approved for clinician review" : "Not approved for direct release"}</p>
                <ul>
                  {reportEnvelope.report.safety.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
                {reportEnvelope.report.review_decision ? (
                  <p className="review-note">
                    Human decision: {reportEnvelope.report.review_decision.approved ? "Approved" : "Rejected"} by{" "}
                    {reportEnvelope.report.review_decision.reviewer_id}
                  </p>
                ) : null}
              </div>
            </div>
          ) : (
            <p className="muted">A finalized report will appear here after the workflow completes or is approved.</p>
          )}
        </section>

        <section className="panel workflow-panel">
          <div className="panel-header">
            <div>
              <p className="eyebrow">Checkpoint Timeline</p>
              <h2>Review, replay, and fork</h2>
            </div>
          </div>

          {deferredCheckpoints.length ? (
            <div className="timeline-stack">
              <label>
                Fork from checkpoint
                <select
                  value={activeCheckpointId}
                  onChange={(event) => setSelectedCheckpointId(event.target.value)}
                >
                  {deferredCheckpoints.map((checkpoint) => (
                    <option key={checkpoint.checkpoint_id} value={checkpoint.checkpoint_id}>
                      Step {checkpoint.step} · {checkpoint.source}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Forked clinical notes
                <textarea rows={3} value={forkNotes} onChange={(event) => setForkNotes(event.target.value)} />
              </label>
              <button type="button" disabled={!currentCase || isBusy} onClick={() => void handleFork()}>
                Create forked case
              </button>

              {deferredCheckpoints.map((checkpoint) => (
                <article
                  key={checkpoint.checkpoint_id}
                  className={`checkpoint-card ${activeCheckpointId === checkpoint.checkpoint_id ? "active" : ""}`}
                >
                  <div className="checkpoint-header">
                    <strong>Step {checkpoint.step}</strong>
                    <small>{checkpoint.next_nodes.join(", ") || "terminal"}</small>
                  </div>
                  <p className="muted">
                    {checkpoint.interrupts.length ? "Interrupted for review" : "Checkpoint saved"}
                  </p>
                  <div className="chip-row">
                    {Object.entries(checkpoint.values_preview).map(([key, value]) => (
                      <span key={key} className="chip subtle">
                        {key}: {String(value)}
                      </span>
                    ))}
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <p className="muted">Checkpoint history will populate after the first workflow run.</p>
          )}
        </section>

        <section className="panel evidence-panel">
          <div className="panel-header">
            <div>
              <p className="eyebrow">Explainability</p>
              <h2>Evidence, agent reasoning, and execution log</h2>
            </div>
          </div>

          {reasoningTrace ? (
            <div className="evidence-layout">
              <div>
                <h3>Evidence</h3>
                {reasoningTrace.evidence.map((citation) => (
                  <article key={citation.citation_id} className="evidence-card">
                    <strong>{citation.title}</strong>
                    <p>{citation.excerpt}</p>
                    <small>
                      {citation.source} {citation.url ? `| ${citation.url}` : ""}
                    </small>
                  </article>
                ))}
              </div>

              <div>
                <h3>Specialist agents</h3>
                {reasoningTrace.specialist_opinions.map((opinion) => (
                  <article key={opinion.specialty} className="agent-card">
                    <strong>{opinion.specialty.replace(/_/g, " ")}</strong>
                    <p>{opinion.summary}</p>
                  </article>
                ))}
                <h3>Execution log</h3>
                <div className="log-stack">
                  {reasoningTrace.execution_log.map((item, index) => (
                    <article key={`${item}-${index}`} className="log-card">
                      {item}
                    </article>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <p className="muted">Reasoning traces, evidence, and node execution logs appear after the workflow runs.</p>
          )}
        </section>
      </main>
    </div>
  );
}
