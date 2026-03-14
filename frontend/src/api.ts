import type {
  CaseResponse,
  ForkResponse,
  ReasoningTrace,
  ReportEnvelope,
  WorkflowCheckpoint,
  WorkflowSummary,
} from "./types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

async function request<T>(path: string, options: RequestInit, token: string): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...(options.headers ?? {}),
    },
  });

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `Request failed with status ${response.status}`);
  }

  return response.json() as Promise<T>;
}

export function createCase(
  token: string,
  payload: { patient_id: string; symptoms: string[]; clinical_notes: string },
) {
  return request<CaseResponse>(
    "/cases",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
}

export function analyzeCase(token: string, caseId: string) {
  return request<{ case_id: string; status: string }>(
    `/cases/${caseId}/analyze`,
    {
      method: "POST",
    },
    token,
  );
}

export function reviewCase(
  token: string,
  caseId: string,
  payload: { approved: boolean; reviewer_notes?: string },
) {
  return request<CaseResponse>(
    `/cases/${caseId}/review`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
}

export function forkCase(
  token: string,
  caseId: string,
  payload: { checkpoint_id?: string; clinical_notes_override?: string },
) {
  return request<ForkResponse>(
    `/cases/${caseId}/fork`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
}

export function getCase(token: string, caseId: string) {
  return request<CaseResponse>(`/cases/${caseId}`, { method: "GET" }, token);
}

export function getWorkflow(token: string, caseId: string) {
  return request<WorkflowSummary>(`/cases/${caseId}/workflow`, { method: "GET" }, token);
}

export function getCheckpoints(token: string, caseId: string) {
  return request<WorkflowCheckpoint[]>(`/cases/${caseId}/checkpoints`, { method: "GET" }, token);
}

export function getReport(token: string, caseId: string, format: "pdf" | "txt" = "txt") {
  return request<ReportEnvelope>(`/cases/${caseId}/report?format=${format}`, { method: "GET" }, token);
}

export function getReasoning(token: string, caseId: string) {
  return request<ReasoningTrace>(`/cases/${caseId}/reasoning`, { method: "GET" }, token);
}
