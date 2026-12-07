import { useState, type FormEvent } from "react";
import { api, setToken } from "../api";
import { Brand, ErrorBox, Field, Spinner } from "../components";
import type { User } from "../types";

export function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await api.login(email, password);
      setToken(result.access_token);
      onLogin(result.user);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <header className="topbar">
        <div className="topbar-inner">
          <Brand />
        </div>
      </header>
      <div className="login-body">
        <form className="login-card" onSubmit={submit}>
          <h1>Sign in</h1>
          <p className="muted small">Laboratory assignments grounded in the course materials.</p>
          <Field label="E-mail">
            <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </Field>
          <Field label="Password">
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </Field>
          <ErrorBox message={error} />
          <button className="button button-primary" type="submit" disabled={busy}>
            {busy ? <Spinner /> : null} Sign in
          </button>
          <p className="login-note">Accounts are created by the course administrator.</p>
        </form>
      </div>
    </div>
  );
}
