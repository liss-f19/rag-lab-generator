import type {
  Assignment,
  AssignmentSummary,
  Course,
  DocumentItem,
  GenerateRequest,
  Health,
  Job,
  JobAccepted,
  JobLog,
  Page,
  User,
} from "./types";

const TOKEN_KEY = "rag-lab-token";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

function readToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

let token: string | null = readToken();
let onUnauthorized: () => void = () => undefined;

export function setToken(value: string | null): void {
  token = value;
  try {
    if (value) localStorage.setItem(TOKEN_KEY, value);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // Private windows may refuse storage; the session then lasts until reload.
  }
}

export function hasToken(): boolean {
  return token !== null;
}

export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`/api/v1${path}`, { ...init, headers });
  if (!response.ok) {
    let code = "HTTP_ERROR";
    let message = `Request failed (${response.status})`;
    let details: Record<string, unknown> = {};
    try {
      const body = await response.json();
      code = body.error?.code ?? code;
      message = body.error?.message ?? message;
      details = body.error?.details ?? {};
    } catch {
      // Not the JSON error envelope; keep the generic message.
    }
    if (response.status === 401 && path !== "/auth/login") onUnauthorized();
    throw new ApiError(response.status, code, message, details);
  }
  const type = response.headers.get("Content-Type") ?? "";
  return (type.includes("application/json") ? response.json() : response.text()) as Promise<T>;
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>("/auth/login", json({ email, password })),
  me: () => request<User>("/auth/me"),
  health: () => request<Health>("/health"),
  courses: () => request<Course[]>("/courses"),
  documents: (params: Record<string, string | number | undefined>) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") query.set(key, String(value));
    }
    return request<Page<DocumentItem>>(`/documents?${query}`);
  },
  uploadDocument: (file: File, metadata: Record<string, unknown>) => {
    const form = new FormData();
    form.append("file", file);
    form.append("metadata", JSON.stringify(metadata));
    return request<{ document_id: string; job_id: string; status_url: string }>("/documents", {
      method: "POST",
      body: form,
    });
  },
  indexCourse: (courseId: string) =>
    request<JobAccepted>(`/courses/${encodeURIComponent(courseId)}/index`, { method: "POST" }),
  retrieve: (courseId: string, body: Record<string, unknown>) =>
    request<JobAccepted>(`/courses/${encodeURIComponent(courseId)}/retrieval`, json(body)),
  job: (jobId: string) => request<Job>(`/jobs/${jobId}`),
  jobLogs: (jobId: string) => request<JobLog[]>(`/jobs/${jobId}/logs`),
  generate: (body: GenerateRequest) => request<JobAccepted>("/assignments/generate", json(body)),
  assignments: (limit = 50, offset = 0) =>
    request<Page<AssignmentSummary>>(`/assignments?limit=${limit}&offset=${offset}`),
  assignment: (assignmentId: string) => request<Assignment>(`/assignments/${assignmentId}`),
  exportMarkdown: (assignmentId: string) =>
    request<string>(`/assignments/${assignmentId}/export?format=markdown`),
};
