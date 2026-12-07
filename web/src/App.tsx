import { useEffect, useState } from "react";
import { api, hasToken, setToken, setUnauthorizedHandler } from "./api";
import { Badge, Brand, Spinner } from "./components";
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

  const signOut = () => {
    setToken(null);
    setUser(null);
    navigate("/generate");
  };

  return (
    <div className="shell">
      <header className="topbar">
        <div className="topbar-inner">
          <Brand />
          <span className="spacer" />
          <div className="user-box">
            <b>{user.display_name}</b>
            <div className="user-role">{user.role}</div>
          </div>
          <button className="button button-small" onClick={signOut}>Sign out</button>
        </div>
      </header>
      <nav className="tabs" aria-label="Main">
        <ul>
          {nav.filter((item) => item.show).map((item) => (
            <li key={item.key}>
              <a href={`#/${item.key}`} className={page === item.key ? "active" : ""}>{item.label}</a>
            </li>
          ))}
        </ul>
      </nav>
      <main className="main">{content}</main>
      <footer className="footer">
        <div className="footer-inner">
          {health ? (
            <>
              <span>System <Badge tone={health.status === "ok" ? "ok" : "bad"}>{health.status}</Badge></span>
              <span>LLM: <b>{health.models.generation}</b></span>
              <span>Embeddings: <b>{health.models.embedding}</b></span>
            </>
          ) : (
            <span>System status unavailable</span>
          )}
          <span className="spacer" />
          <span>RAG Lab Generator · diploma project</span>
        </div>
      </footer>
    </div>
  );
}
