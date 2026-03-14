export type EvidenceCitation = {
  citation_id: string;
  title: string;
  source: string;
  excerpt: string;
  url?: string;
  score: number;
};

export type DiagnosisCandidate = {
  label: string;
  confidence: number;
  rationale: string;
  citations: EvidenceCitation[];
};

export type SafetyValidationResult = {
  approved: boolean;
  low_confidence: boolean;
  unsupported_claims: string[];
  warnings: string[];
};

export type SpecialistOpinion = {
  specialty: string;
  summary: string;
  ranked_diagnoses: DiagnosisCandidate[];
  recommended_tests: string[];
};

export type WorkflowInterrupt = {
  interrupt_id: string;
  payload: Record<string, string | string[]>;
};

export type WorkflowCheckpoint = {
  checkpoint_id: string;
  created_at: string;
  next_nodes: string[];
  interrupts: WorkflowInterrupt[];
  step: number;
  source: string;
  values_preview: Record<string, string | boolean>;
};

export type WorkflowSummary = {
  thread_id: string;
  latest_checkpoint_id?: string | null;
  checkpoint_count: number;
  next_nodes: string[];
  interrupted: boolean;
  waiting_for_review: boolean;
};

export type ReviewDecision = {
  approved: boolean;
  reviewer_id: string;
  reviewer_role: string;
  notes?: string | null;
  decided_at: string;
};

export type PatientCase = {
  case_id: string;
  thread_id: string;
  parent_case_id?: string | null;
  patient_id: string;
  submitted_by: string;
  created_at: string;
  status: "created" | "running" | "awaiting_review" | "completed" | "failed" | "rejected";
  query: {
    symptoms: string[];
    clinical_notes: string;
  };
  normalized_record?: {
    demographics: Record<string, string>;
    medical_history: string[];
    labs: Record<string, string>;
    medications: string[];
    allergies: string[];
  };
  last_error?: string | null;
  latest_checkpoint_id?: string | null;
  review_required: boolean;
  review_decision?: ReviewDecision | null;
};

export type CaseResponse = {
  case: PatientCase;
  report_available: boolean;
  reasoning_available: boolean;
  workflow?: WorkflowSummary | null;
};

export type DiagnosticReport = {
  case_id: string;
  summary: string;
  ranked_diagnoses: DiagnosisCandidate[];
  recommended_tests: string[];
  evidence: EvidenceCitation[];
  reasoning_summary: string;
  safety: SafetyValidationResult;
  disclaimer: string;
  generated_at: string;
  download_url?: string;
  review_decision?: ReviewDecision | null;
};

export type ReportEnvelope = {
  report: DiagnosticReport;
  download_format: "pdf" | "txt";
  download_content_type: string;
  download_body: string;
};

export type ReasoningTrace = {
  case_id: string;
  retrieval_query: string;
  evidence: EvidenceCitation[];
  specialist_opinions: SpecialistOpinion[];
  aggregation_summary: string;
  safety_result: SafetyValidationResult;
  execution_log: string[];
};

export type ForkResponse = {
  source_case_id: string;
  forked_case: PatientCase;
  workflow?: WorkflowSummary | null;
};
