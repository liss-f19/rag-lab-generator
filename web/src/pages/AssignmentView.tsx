import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Badge, ErrorBox, Spinner, statusTone } from "../components";
import type { Assignment, CitedItem, Evidence, Section } from "../types";

const LIST_SECTIONS: Array<[string, string]> = [
  ["prerequisites", "Prerequisites"],
  ["objectives", "Objectives"],
  ["environment_and_tools", "Environment and tools"],
];

function Citations({ labels, evidence, active, onSelect }: {
  labels: string[];
  evidence: Map<string, Evidence>;
  active: string | null;
  onSelect: (label: string) => void;
}) {
  if (!labels.length) return <Badge tone="bad">no source</Badge>;
  return (
    <>
      {labels.map((label) => {
        const item = evidence.get(label);
        const tone = !item ? "bad" : item.knowledge_base === "primary" ? "primary" : "supplementary";
        return (
          <button
            key={label}
            type="button"
            className={`cite cite-${tone}${active === label ? " cite-active" : ""}`}
            onClick={() => onSelect(label)}
            title={item ? `${item.filename} — ${item.section_path.join(" › ")}` : "Unknown source"}
          >
            {label}
          </button>
        );
      })}
    </>
  );
}

function ItemList(props: {
  items: CitedItem[];
  evidence: Map<string, Evidence>;
  active: string | null;
  onSelect: (label: string) => void;
}) {
  return (
    <ul className="items">
      {props.items.map((item, index) => (
        <li key={index} className={item.support_status === "unsupported" ? "item-unsupported" : ""}>
          <span>{item.text}</span>{" "}
          <Citations labels={item.evidence} evidence={props.evidence} active={props.active} onSelect={props.onSelect} />
        </li>
      ))}
    </ul>
  );
}

function EvidencePanel({ item, unknown }: { item: Evidence | undefined; unknown: string | null }) {
  if (!item) {
    return (
      <div className="evidence-empty">
        {unknown ? `No retrieved fragment is labelled ${unknown}.` : "Click a citation such as E3 to see the fragment of the course materials it refers to."}
      </div>
    );
  }
  return (
    <div className="evidence">
      <div className="evidence-head">
        <span className="evidence-label">{item.label}</span>
        <Badge tone={item.knowledge_base === "primary" ? "ok" : "warn"}>{item.knowledge_base}</Badge>
        <span className="muted small">similarity {item.similarity.toFixed(2)}</span>
      </div>
      <p className="evidence-file">{item.filename}</p>
      <p className="evidence-path">{item.section_path.join(" › ") || "—"}{item.page_number ? `, page ${item.page_number}` : ""}</p>
      {!item.resolved && (
        <div className="alert alert-warn">This fragment no longer exists: the document was re-indexed after generation.</div>
      )}
      <pre className="evidence-text">{item.excerpt}</pre>
    </div>
  );
}

export function AssignmentView({ assignmentId }: { assignmentId: string }) {
  const [assignment, setAssignment] = useState<Assignment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    setAssignment(null);
    setSelected(null);
    api.assignment(assignmentId).then(setAssignment).catch((exc) => setError(exc.message));
  }, [assignmentId]);

  const evidence = useMemo(
    () => new Map((assignment?.evidence ?? []).map((item) => [item.label, item])),
    [assignment],
  );

  if (error) return <div className="page"><ErrorBox message={error} /></div>;
  if (!assignment) return <div className="page"><Spinner /> Loading…</div>;

  const byKey = (key: string): Section[] => assignment.sections.filter((section) => section.key === key);
  const tasks = byKey("tasks").sort((a, b) => a.position - b.position);
  const rubric = byKey("assessment_rubric")[0]?.content.items ?? [];
  const submission = byKey("submission_requirements")[0]?.content.items ?? [];
  const errors = assignment.issues.filter((issue) => issue.severity === "error");
  const warnings = assignment.issues.filter((issue) => issue.severity === "warning");
  const timings = assignment.generation.timings_ms ?? {};
  const seconds = ((timings.retrieval_ms ?? 0) + (timings.generation_ms ?? 0) + (timings.validation_ms ?? 0)) / 1000;
  const select = (label: string) => setSelected(label);

  const download = async () => {
    setExporting(true);
    try {
      const text = await api.exportMarkdown(assignment.assignment_id);
      const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${assignment.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 60) || "assignment"}.md`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="page page-wide">
      <header className="page-head">
        <p className="eyebrow">Laboratory assignment</p>
        <div className="head-row">
          <h1>{assignment.title}</h1>
          <span className="spacer" />
          <button className="button" onClick={download} disabled={assignment.status !== "complete" || exporting} title={assignment.status !== "complete" ? "Only complete assignments can be exported" : "Download Markdown with sources"}>
            {exporting ? <Spinner /> : null} Export Markdown
          </button>
        </div>
        <dl className="meta">
          <div><dt>Course</dt><dd>{assignment.course_id}</dd></div>
          <div className="meta-wide"><dt>Topic</dt><dd>{assignment.configuration.topic}</dd></div>
          <div><dt>Difficulty</dt><dd>{assignment.configuration.difficulty}</dd></div>
          <div><dt>Duration</dt><dd>{assignment.configuration.expected_duration_minutes} min</dd></div>
          <div>
            <dt>Status</dt>
            <dd><Badge tone={statusTone(assignment.status)}>{assignment.status}</Badge> <Badge tone="muted">{assignment.mode}</Badge></dd>
          </div>
          <div className="meta-wide">
            <dt>Generated by</dt>
            <dd>
              {assignment.generation.generation_model ?? "—"}
              {seconds ? `, ${seconds.toFixed(0)} s` : ""}
              {assignment.generation.completion_tokens ? `, ${assignment.generation.completion_tokens} tokens` : ""}
            </dd>
          </div>
        </dl>
      </header>

      {errors.length > 0 && (
        <div className="alert alert-bad">
          <b>Not complete: the assignment failed validation.</b>
          <ul>{errors.map((issue, index) => <li key={index}><code>{issue.code}</code> {issue.section ? `${issue.section}${issue.item ? `, ${issue.item}` : ""}: ` : ""}{issue.message}</li>)}</ul>
        </div>
      )}
      {warnings.length > 0 && (
        <details className="alert alert-warn">
          <summary>{warnings.length} warning{warnings.length > 1 ? "s" : ""} to review</summary>
          <ul>{warnings.map((issue, index) => <li key={index}><code>{issue.code}</code> {issue.section ? `${issue.section}${issue.item ? `, ${issue.item}` : ""}: ` : ""}{issue.message}</li>)}</ul>
        </details>
      )}

      <div className="assignment-layout">
        <article className="assignment">
          {LIST_SECTIONS.map(([key, heading]) => {
            const items = byKey(key)[0]?.content.items ?? [];
            return items.length ? (
              <section key={key}>
                <h2>{heading}</h2>
                <ItemList items={items} evidence={evidence} active={selected} onSelect={select} />
              </section>
            ) : null;
          })}

          {tasks.length > 0 && <h2>Tasks</h2>}
          {tasks.map((task) => (
            <section key={task.position} className="task">
              <h3>
                Stage {task.position + 1}: {task.content.title}
                {task.content.points ? <span className="points">{task.content.points} p.</span> : null}
              </h3>
              {task.content.description && <p>{task.content.description}</p>}
              <ItemList items={task.content.requirements ?? []} evidence={evidence} active={selected} onSelect={select} />
            </section>
          ))}

          {submission.length > 0 && (
            <section>
              <h2>Submission requirements</h2>
              <ItemList items={submission} evidence={evidence} active={selected} onSelect={select} />
            </section>
          )}

          {rubric.length > 0 && (
            <section>
              <h2>Assessment rubric</h2>
              <table className="table">
                <thead><tr><th>Criterion</th><th className="num">Points</th></tr></thead>
                <tbody>
                  {rubric.map((row, index) => (
                    <tr key={index}><td>{row.criterion}</td><td className="num">{row.points}</td></tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </article>

        <aside className="card evidence-panel">
          <h2>Source</h2>
          <EvidencePanel item={selected ? evidence.get(selected) : undefined} unknown={selected && !evidence.get(selected) ? selected : null} />
          <h3 className="evidence-list-title">All retrieved fragments ({assignment.evidence.length})</h3>
          <ul className="evidence-list">
            {assignment.evidence.map((item) => (
              <li key={item.label}>
                <button type="button" className={`linklike${selected === item.label ? " active" : ""}`} onClick={() => select(item.label)}>
                  <b>{item.label}</b> {item.filename}
                </button>
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </div>
  );
}
