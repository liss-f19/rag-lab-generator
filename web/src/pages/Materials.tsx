import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { Badge, ErrorBox, Field, JobProgress, Spinner, statusTone } from "../components";
import { useJob } from "../hooks";
import type { Course, DocumentItem } from "../types";

export function Materials() {
  const [courses, setCourses] = useState<Course[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [filterCourse, setFilterCourse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<FileList | null>(null);
  const [courseId, setCourseId] = useState("operating-systems");
  const [knowledgeBase, setKnowledgeBase] = useState<"primary" | "supplementary">("primary");
  const [documentType, setDocumentType] = useState("");
  const [uploading, setUploading] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const { job, logs } = useJob(jobId);

  const reload = useCallback(() => {
    api.courses().then(setCourses).catch((exc) => setError(exc.message));
    api
      .documents({ course_id: filterCourse || undefined, limit: 100 })
      .then((page) => {
        setDocuments(page.items);
        setTotal(page.total);
      })
      .catch((exc) => setError(exc.message));
  }, [filterCourse]);

  useEffect(reload, [reload]);
  useEffect(() => {
    if (job && (job.status === "succeeded" || job.status === "failed")) reload();
  }, [job, reload]);

  const upload = async (event: FormEvent) => {
    event.preventDefault();
    if (!files?.length) return;
    setError(null);
    let last: string | null = null;
    try {
      for (const file of Array.from(files)) {
        setUploading(file.name);
        const accepted = await api.uploadDocument(file, {
          course_id: courseId,
          knowledge_base: knowledgeBase,
          document_type: documentType || null,
        });
        last = accepted.job_id;
      }
      setJobId(last);
      reload();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setUploading(null);
    }
  };

  const reindex = async (course: string) => {
    setError(null);
    try {
      const accepted = await api.indexCourse(course);
      setJobId(accepted.job_id);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  };

  return (
    <div className="page page-wide">
      <header className="page-head">
        <p className="eyebrow">Knowledge bases</p>
        <h1>Course materials</h1>
        <p className="muted">PDF, HTML, TXT and Markdown files. Primary materials are authoritative for requirements; supplementary ones only add context.</p>
      </header>
      <ErrorBox message={error} />

      <div className="grid-3">
        {courses.map((course) => (
          <div className="card stat" key={course.course_id}>
            <p className="stat-label">{course.course_id}</p>
            <p className="stat-value">{course.indexed}<span className="muted">/{course.documents}</span></p>
            <p className="muted small">documents indexed</p>
            <button className="button button-small" onClick={() => reindex(course.course_id)}>Re-index course</button>
          </div>
        ))}
        <form className="card form span-2" onSubmit={upload}>
          <h2>Upload</h2>
          <input type="file" multiple accept=".md,.markdown,.txt,.html,.htm,.pdf" onChange={(e) => setFiles(e.target.files)} />
          <div className="row">
            <Field label="Course"><input value={courseId} onChange={(e) => setCourseId(e.target.value)} required /></Field>
            <Field label="Knowledge base">
              <select value={knowledgeBase} onChange={(e) => setKnowledgeBase(e.target.value as "primary" | "supplementary")}>
                <option value="primary">Primary</option>
                <option value="supplementary">Supplementary</option>
              </select>
            </Field>
          </div>
          <Field label="Document type" hint="Optional, e.g. tutorial, lab_task.">
            <input value={documentType} onChange={(e) => setDocumentType(e.target.value)} />
          </Field>
          <button className="button button-primary" type="submit" disabled={!files?.length || uploading !== null}>
            {uploading ? <><Spinner /> {uploading}</> : "Upload and index"}
          </button>
        </form>
      </div>

      {jobId && (
        <div className="card">
          <h2>Last job</h2>
          <JobProgress job={job} logs={logs} />
        </div>
      )}

      <div className="head-row">
        <h2>Documents ({total})</h2>
        <span className="spacer" />
        <select value={filterCourse} onChange={(e) => setFilterCourse(e.target.value)}>
          <option value="">All courses</option>
          {courses.map((course) => <option key={course.course_id} value={course.course_id}>{course.course_id}</option>)}
        </select>
      </div>
      {documents === null ? (
        <p><Spinner /> Loading…</p>
      ) : (
        <table className="table card">
          <thead>
            <tr><th>File</th><th>Course</th><th>Base</th><th>Type</th><th className="num">Fragments</th><th>Status</th></tr>
          </thead>
          <tbody>
            {documents.map((doc) => (
              <tr key={doc.document_id}>
                <td><b>{doc.filename}</b>{doc.error_message && <div className="small bad">{doc.error_message}</div>}</td>
                <td>{doc.course_id}</td>
                <td><Badge tone={doc.knowledge_base === "primary" ? "info" : "muted"}>{doc.knowledge_base}</Badge></td>
                <td className="muted">{String(doc.metadata.document_type ?? "—")}</td>
                <td className="num">{doc.chunk_count}</td>
                <td><Badge tone={statusTone(doc.ingestion_status)}>{doc.ingestion_status}</Badge></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
