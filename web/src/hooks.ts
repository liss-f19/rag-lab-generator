import { useEffect, useState } from "react";
import { api } from "./api";
import type { Job, JobLog } from "./types";

/** Current hash route, e.g. "#/assignments/123" -> ["assignments", "123"]. */
export function useHashRoute(): string[] {
  const read = () => window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const [parts, setParts] = useState<string[]>(read);
  useEffect(() => {
    const onChange = () => setParts(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return parts;
}

export function navigate(path: string): void {
  window.location.hash = path.startsWith("#") ? path : `#${path}`;
}

const TERMINAL = new Set(["succeeded", "failed"]);

/** Polls a job every two seconds until it succeeds or fails (Stage 2, Section 6.3). */
export function useJob(jobId: string | null): { job: Job | null; logs: JobLog[]; error: string | null } {
  const [job, setJob] = useState<Job | null>(null);
  const [logs, setLogs] = useState<JobLog[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    let timer: number | undefined;
    setJob(null);
    setLogs([]);
    setError(null);
    const poll = async () => {
      try {
        const [current, entries] = await Promise.all([api.job(jobId), api.jobLogs(jobId)]);
        if (cancelled) return;
        setJob(current);
        setLogs(entries);
        if (!TERMINAL.has(current.status)) timer = window.setTimeout(poll, 2000);
      } catch (exc) {
        if (!cancelled) setError(exc instanceof Error ? exc.message : String(exc));
      }
    };
    void poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [jobId]);

  return { job, logs, error };
}

/** Seconds since a timestamp, refreshed every second while `active`. */
export function useElapsed(since: string | null, active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active]);
  if (!since) return 0;
  return Math.max(0, Math.round((now - new Date(since).getTime()) / 1000));
}
