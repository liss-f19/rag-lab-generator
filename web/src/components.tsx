import type { ReactNode } from "react";
import { useElapsed } from "./hooks";
import type { Job, JobLog } from "./types";

export function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark">RAG</span>
      <span className="brand-name">
        Lab Generator
        <span className="brand-sub">Laboratory assignments from course materials</span>
      </span>
    </div>
  );
}

export function Badge({ tone, children }: { tone: "ok" | "warn" | "bad" | "info" | "muted"; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function statusTone(status: string): "ok" | "warn" | "bad" | "info" | "muted" {
  if (["complete", "passed", "indexed", "succeeded"].includes(status)) return "ok";
  if (["incomplete", "blocked", "failed"].includes(status)) return "bad";
  if (["running", "processing"].includes(status)) return "info";
  if (status === "queued") return "warn";
  return "muted";
}

export function ErrorBox({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="alert alert-bad" role="alert">
      {message}
    </div>
  );
}

export function Spinner() {
  return <span className="spinner" aria-hidden="true" />;
}

export function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return minutes ? `${minutes} min ${rest.toString().padStart(2, "0")} s` : `${rest} s`;
}

const EVENT_TEXT: Record<string, string> = {
  "job.queued": "Queued",
  "job.started": "Started",
  "job.succeeded": "Finished",
  "job.failed": "Failed",
};

export function JobProgress({ job, logs, hint }: { job: Job | null; logs: JobLog[]; hint?: string }) {
  const active = job !== null && (job.status === "queued" || job.status === "running");
  const elapsed = useElapsed(job?.created_at ?? null, active);
  if (!job) {
    return (
      <div className="progress">
        <Spinner /> Sending the request…
      </div>
    );
  }
  return (
    <div className="progress">
      <div className="progress-head">
        {active && <Spinner />}
        <Badge tone={statusTone(job.status)}>{job.status}</Badge>
        {active && <span className="muted">{formatDuration(elapsed)}</span>}
      </div>
      {active && hint && <p className="muted small">{hint}</p>}
      <ol className="timeline">
        {logs.map((log, index) => (
          <li key={index} className={`timeline-${log.level}`}>
            <b>{EVENT_TEXT[log.event_type] ?? log.event_type}</b> — {log.message}
          </li>
        ))}
      </ol>
      {job.error && (
        <div className="alert alert-bad">
          <b>{job.error.code}</b>: {job.error.message}
        </div>
      )}
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}
