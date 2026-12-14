import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { ErrorBox, Field, JobProgress, Spinner } from "../components";
import { navigate, useJob } from "../hooks";
import type { Course, GenerateRequest, Health } from "../types";

const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

export function Generate({ health }: { health: Health | null }) {
  const [courses, setCourses] = useState<Course[]>([]);
  const [courseId, setCourseId] = useState("");
  const [topic, setTopic] = useState("");
  const [outcomes, setOutcomes] = useState("");
  const [competencies, setCompetencies] = useState("");
  const [difficulty, setDifficulty] = useState<GenerateRequest["difficulty"]>("intermediate");
  const [stage, setStage] = useState("");
  const [duration, setDuration] = useState(90);
  const [format, setFormat] = useState<GenerateRequest["assignment_format"]>("individual_lab");
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { job, logs, error: pollError } = useJob(jobId);

  useEffect(() => {
    api
      .courses()
      .then((items) => {
        setCourses(items);
        if (items.length) setCourseId((current) => current || items[0].course_id);
      })
      .catch((exc) => setError(exc.message));
  }, []);

  useEffect(() => {
    const assignmentId = job?.result?.assignment_id;
    if (job?.status === "succeeded" && typeof assignmentId === "string") {
      navigate(`/assignments/${assignmentId}`);
    }
  }, [job]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const accepted = await api.generate({
        course_id: courseId,
        topic,
        learning_outcomes: lines(outcomes),
        target_competencies: lines(competencies),
        difficulty,
        course_stage: stage || null,
        expected_duration_minutes: duration,
        assignment_format: format,
      });
      setJobId(accepted.job_id);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  const running = jobId !== null && job?.status !== "failed";
  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">New assignment</p>
        <h1>Generate a laboratory assignment</h1>
        <p className="muted">
          The system retrieves fragments of the course materials, drafts the assignment with the language
          model{health?.models.generation ? ` (${health.models.generation})` : ""}, and checks that every
          requirement cites the primary materials.
        </p>
      </header>

      <div className="grid-2">
        <form className="card form" onSubmit={submit}>
          <Field label="Course">
            <select value={courseId} onChange={(e) => setCourseId(e.target.value)} required disabled={running}>
              {courses.length === 0 && <option value="">No course has materials yet</option>}
              {courses.map((course) => (
                <option key={course.course_id} value={course.course_id}>
                  {course.course_id} — {course.indexed}/{course.documents} documents indexed
                </option>
              ))}
            </select>
          </Field>
          <Field label="Topic" hint="What the assignment is about.">
            <input
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="e.g. Thread synchronization with mutexes and condition variables"
              minLength={3}
              required
              disabled={running}
            />
          </Field>
          <Field label="Learning outcomes" hint="One per line.">
            <textarea
              rows={3}
              value={outcomes}
              onChange={(e) => setOutcomes(e.target.value)}
              placeholder={"Protect shared data with a mutex\nCoordinate threads with a condition variable"}
              disabled={running}
            />
          </Field>
          <Field label="Target competencies" hint="Optional, one per line.">
            <textarea rows={2} value={competencies} onChange={(e) => setCompetencies(e.target.value)} disabled={running} />
          </Field>
          <div className="row">
            <Field label="Difficulty">
              <select value={difficulty} onChange={(e) => setDifficulty(e.target.value as GenerateRequest["difficulty"])} disabled={running}>
                <option value="introductory">Introductory</option>
                <option value="intermediate">Intermediate</option>
                <option value="advanced">Advanced</option>
              </select>
            </Field>
            <Field label="Format">
              <select value={format} onChange={(e) => setFormat(e.target.value as GenerateRequest["assignment_format"])} disabled={running}>
                <option value="individual_lab">Individual lab</option>
                <option value="team_project">Team project</option>
                <option value="practice_exercise">Practice exercise</option>
              </select>
            </Field>
          </div>
          <div className="row">
            <Field label="Course stage" hint="Optional, e.g. after lectures 5–6.">
              <input value={stage} onChange={(e) => setStage(e.target.value)} disabled={running} />
            </Field>
            <Field label={`Duration: ${duration} min`}>
              <input type="range" min={30} max={240} step={15} value={duration} onChange={(e) => setDuration(Number(e.target.value))} disabled={running} />
            </Field>
          </div>
          <ErrorBox message={error} />
          <button className="button button-primary" type="submit" disabled={busy || running || !courseId}>
            {busy ? <Spinner /> : null} Generate
          </button>
        </form>

        <section className="card">
          <h2>Progress</h2>
          {jobId ? (
            <>
              <JobProgress
                job={job}
                logs={logs}
                hint="The model runs locally on the processor; an assignment usually takes a few minutes."
              />
              <ErrorBox message={pollError} />
              {job?.status === "failed" && (
                <button className="button" onClick={() => setJobId(null)}>
                  Try again
                </button>
              )}
            </>
          ) : (
            <ol className="steps">
              <li>Retrieve fragments: primary materials for requirements, supplementary ones for context.</li>
              <li>Draft the assignment with the language model, citing fragments as [E1], [E2]…</li>
              <li>Validate: required sections, valid citations, primary evidence for every mandatory requirement.</li>
              <li>Store the result; an assignment that fails validation is marked incomplete, not presented as finished.</li>
            </ol>
          )}
        </section>
      </div>
    </div>
  );
}
