// Shapes of the /api/v1 responses used by the client.

export type Role = "instructor" | "student" | "researcher" | "administrator";

export interface User {
  user_id: string;
  email: string;
  display_name: string;
  role: Role;
}

export interface Health {
  status: "ok" | "degraded";
  version: string;
  checks: Record<string, string>;
  models: Record<string, string>;
}

export interface Course {
  course_id: string;
  name: string;
  documents: number;
  indexed: number;
}

export interface DocumentItem {
  document_id: string;
  course_id: string;
  knowledge_base: "primary" | "supplementary";
  filename: string;
  media_type: string;
  metadata: Record<string, unknown>;
  ingestion_status: "queued" | "processing" | "indexed" | "failed";
  error_message: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed";

export interface Job {
  job_id: string;
  job_type: string;
  status: JobStatus;
  course_id: string | null;
  document_id: string | null;
  result: Record<string, unknown> | null;
  error: { code: string; message: string } | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface JobAccepted {
  job_id: string;
  status: JobStatus;
  status_url: string;
}

export interface JobLog {
  level: string;
  event_type: string;
  message: string;
  details: Record<string, unknown>;
}

export interface CitedItem {
  text: string;
  evidence: string[];
  support_status: string;
  is_mandatory: boolean;
}

export interface Section {
  key: string;
  position: number;
  content: {
    text?: string;
    title?: string;
    description?: string;
    points?: number;
    items?: Array<CitedItem & { criterion?: string; points?: number }>;
    requirements?: CitedItem[];
  };
}

export interface Evidence {
  label: string;
  chunk_id: string;
  document_id: string;
  filename: string;
  knowledge_base: "primary" | "supplementary";
  section_path: string[];
  page_number: number | null;
  excerpt: string;
  similarity: number;
  resolved: boolean;
}

export interface Issue {
  code: string;
  severity: "error" | "warning";
  message: string;
  section: string | null;
  item: string | null;
}

export interface Assignment {
  assignment_id: string;
  course_id: string;
  owner_id: string;
  mode: "official" | "practice";
  status: "complete" | "incomplete";
  validation_status: "passed" | "blocked";
  retrieval_architecture: string;
  title: string;
  configuration: GenerateRequest;
  sections: Section[];
  evidence: Evidence[];
  issues: Issue[];
  generation: {
    generation_model?: string;
    embedding_model?: string;
    prompt_version?: string;
    prompt_tokens?: number;
    completion_tokens?: number;
    timings_ms?: Record<string, number>;
  };
  created_at: string | null;
}

export interface AssignmentSummary {
  assignment_id: string;
  course_id: string;
  mode: string;
  status: "complete" | "incomplete";
  validation_status: string;
  title: string;
  topic: string;
  created_at: string;
}

export interface GenerateRequest {
  course_id: string;
  topic: string;
  learning_outcomes: string[];
  difficulty: "introductory" | "intermediate" | "advanced";
  course_stage: string | null;
  target_competencies: string[];
  expected_duration_minutes: number;
  assignment_format: "individual_lab" | "team_project" | "practice_exercise";
}

export interface RetrievalEvidence {
  chunk_id: string;
  document_id: string;
  filename: string;
  knowledge_base: string;
  section_path: string[];
  page_number: number | null;
  similarity: number;
  score: number;
  excerpt: string;
}
