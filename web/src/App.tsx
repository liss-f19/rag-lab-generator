import { useEffect, useState } from "react";
import { api, hasToken, setToken, setUnauthorizedHandler } from "./api";
import { Badge, Spinner } from "./components";
import { navigate, useHashRoute } from "./hooks";
import { AssignmentView } from "./pages/AssignmentView";
import { Assignments } from "./pages/Assignments";
import { Generate } from "./pages/Generate";
import { Login } from "./pages/Login";
import { Materials } from "./pages/Materials";
import { Search } from "./pages/Search";
import type { Health, User } from "./types";

const MAINTAINERS = new Set(["instructor", "administrator"]);

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(hasToken());
  const [health, setHealth] = useState<Health | null>(null);
  const route = useHashRoute();

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setToken(null);
      setUser(null);
    });
    if (hasToken()) {
      api
        .me()
        .then(setUser)
        .catch(() => setToken(null))
        .finally(() => setChecking(false));
    }
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  if (checking) {
    return <div className="center"><Spinner /> Loading…</div>;
  }
  if (!user) return <Login onLogin={setUser} />;

  const canMaintain = MAINTAINERS.has(user.role);
  const page = route[0] ?? "generate";
  const nav = [
    { key: "generate", label: "Generate", show: true },
    { key: "assignments", label: "Assignments", show: true },
    { key: "materials", label: "Course materials", show: canMaintain },
    { key: "search", label: "Search", show: user.role !== "student" },
  ];

  let content;
  if (page === "assignments" && route[1]) content = <AssignmentView assignmentId={route[1]} />;
  else if (page === "assignments") content = <Assignments />;
  else if (page === "materials" && canMaintain) content = <Materials />;
  else if (page === "search" && user.role !== "student") content = <Search />;
  else content = <Generate health={health} />;

  return (
    <div className="shell">
      <nav className="sidebar">
        <div className="brand">
          <span className="brand-mark">RAG</span>
          <span>Lab Generator</span>
        </div>
        <ul className="nav">
          {nav.filter((item) => item.show).map((item) => (
            <li key={item.key}>
              <a href={`#/${item.key}`} className={page === item.key ? "active" : ""}>{item.label}</a>
            </li>
          ))}
        </ul>
        <div className="sidebar-foot">
          {health && (
            <div className="models">
              <p><Badge tone={health.status === "ok" ? "ok" : "bad"}>{health.status}</Badge></p>
              <p className="small">LLM: {health.models.generation}</p>
              <p className="small">Embeddings: {health.models.embedding}</p>
            </div>
          )}
          <p className="small"><b>{user.display_name}</b><br />{user.role}</p>
          <button
            className="button button-small"
            onClick={() => {
              setToken(null);
              setUser(null);
              navigate("/generate");
            }}
          >
            Sign out
          </button>
        </div>
      </nav>
      <main className="main">{content}</main>
    </div>
  );
}
