import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, ErrorBox, Spinner, statusTone } from "../components";
import { navigate } from "../hooks";
import type { AssignmentSummary } from "../types";

export function Assignments() {
  const [items, setItems] = useState<AssignmentSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.assignments().then((page) => setItems(page.items)).catch((exc) => setError(exc.message));
  }, []);

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Library</p>
        <div className="head-row">
          <h1>Assignments</h1>
          <span className="spacer" />
          <button className="button button-primary" onClick={() => navigate("/generate")}>New assignment</button>
        </div>
      </header>
      <ErrorBox message={error} />
      {items === null && !error && <p><Spinner /> Loading…</p>}
      {items?.length === 0 && <div className="card empty">No assignments yet. Generate the first one.</div>}
      {items && items.length > 0 && (
        <table className="table table-click card">
          <thead>
            <tr><th>Title</th><th>Topic</th><th>Course</th><th>Status</th><th>Created</th></tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.assignment_id} onClick={() => navigate(`/assignments/${item.assignment_id}`)}>
                <td><b>{item.title}</b></td>
                <td className="muted">{item.topic}</td>
                <td className="nowrap">{item.course_id}</td>
                <td><Badge tone={statusTone(item.status)}>{item.status}</Badge> {item.mode === "practice" && <Badge tone="muted">practice</Badge>}</td>
                <td className="muted nowrap">{new Date(item.created_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
