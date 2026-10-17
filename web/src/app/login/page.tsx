"use client";

import { Suspense, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ApiError, api } from "@/lib/api";
import { safeNextPath } from "@/lib/safe-next";
import { Panel } from "@/components/shell/Panel";
import { PillButton } from "@/components/shell/PillButton";
import "./login.css";

export default function LoginPage() {
  return (
    <div className="login-page">
      <Panel className="login-panel">
        <p className="login-eyebrow">Jcode Control Room</p>
        <h1 className="login-title">Sign in</h1>
        <Suspense fallback={null}>
          <LoginForm />
        </Suspense>
      </Panel>
    </div>
  );
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = safeNextPath(searchParams.get("next"));
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api.auth.login(username.trim(), password);
      router.replace(next);
    } catch (reason) {
      setError(loginErrorMessage(reason));
      setBusy(false);
    }
  };

  return (
    <form className="login-form" onSubmit={(event) => void submit(event)}>
      <label className="login-field">
        <span>Username</span>
        <input name="username" autoComplete="username" autoCapitalize="none" spellCheck={false} value={username} onChange={(event) => setUsername(event.target.value)} required autoFocus />
      </label>
      <label className="login-field">
        <span>Password</span>
        <input type="password" name="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
      </label>
      {error ? <p className="login-error" role="alert">{error}</p> : null}
      <PillButton type="submit" className="login-submit" disabled={busy || !username.trim() || !password}>
        {busy ? "Signing in…" : "Sign in"}
      </PillButton>
    </form>
  );
}

function loginErrorMessage(reason: unknown): string {
  if (reason instanceof ApiError) {
    if (reason.status === 401) return "Wrong username or password";
    if (reason.status === 429) return "Too many attempts, try again later";
  }
  return "Could not sign in. Check your connection and try again.";
}
