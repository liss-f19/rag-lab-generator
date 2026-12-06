import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { Badge, ErrorBox, Field, Spinner } from "../components";
import { useJob } from "../hooks";
import type { Course, RetrievalEvidence } from "../types";

export function Search() {
  const [courses, setCourses] = useState<Course[]>([]);
  const [courseId, setCourseId] = useState("");
  const [query, setQuery] = useState("");
  const [purpose, setPurpose] = useState<"context" | "mandatory">("context");
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { job } = useJob(jobId);

  useEffect(() => {
    api
      .courses()
      .then((items) => {
        setCourses(items);
        if (items.length) setCourseId(items[0].course_id);
      })
      .catch((exc) => setError(exc.message));
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      const accepted = await api.retrieve(courseId, { query, top_k: 6, purpose });
      setJobId(accepted.job_id);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  };

  const running = job !== null && (job.status === "queued" || job.status === "running");
  const evidence = (job?.result?.evidence ?? []) as RetrievalEvidence[];
  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Retrieval preview</p>
        <h1>Search the course materials</h1>
        <p className="muted">Shows which fragments the generator would receive for a question.</p>
      </header>
      <form className="card form search-form" onSubmit={submit}>
        <div className="row">
          <Field label="Course">
            <select value={courseId} onChange={(e) => setCourseId(e.target.value)}>
              {courses.map((course) => <option key={course.course_id} value={course.course_id}>{course.course_id}</option>)}
            </select>
          </Field>
          <Field label="Evidence for">
            <select value={purpose} onChange={(e) => setPurpose(e.target.value as "context" | "mandatory")}>
              <option value="context">Context (primary and supplementary)</option>
              <option value="mandatory">Mandatory requirements (primary only)</option>
            </select>
          </Field>
        </div>
        <Field label="Question">
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="How do I create a named pipe with mkfifo?" required />
        </Field>
        <button className="button button-primary" type="submit" disabled={!courseId || running}>
          {running ? <Spinner /> : null} Search
        </button>
      </form>
      <ErrorBox message={error ?? (job?.error ? job.error.message : null)} />
      {evidence.map((item, index) => (
        <div className="card result" key={item.chunk_id}>
          <div className="head-row">
            <b>{index + 1}. {item.filename}</b>
            <Badge tone={item.knowledge_base === "primary" ? "info" : "muted"}>{item.knowledge_base}</Badge>
            <span className="spacer" />
            <span className="muted small">similarity {item.similarity.toFixed(3)}</span>
          </div>
          <p className="evidence-path">{item.section_path.join(" › ")}</p>
          <pre className="evidence-text">{item.excerpt}</pre>
        </div>
      ))}
    </div>
  );
}
