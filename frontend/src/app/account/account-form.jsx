"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

const headings = { login: "Sign in", register: "Create a citizen account", forgot: "Reset your password",
  activate: "Verify email and set a password", reset: "Choose a new password" };
const input = "mt-1 w-full rounded-md border border-stone-400 bg-card px-3 py-2";
const button = "ui-button ui-button-primary";

export async function send(path, method, body) {
  const response = await fetch(`/api/account/${path}`, { method, cache: "no-store",
    ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || "Account action unavailable.");
  return result;
}

export function AccountSignInLink({ destination }) {
  return <Link className={button} href={`/account?next=${encodeURIComponent(destination)}`}>Sign in</Link>;
}

export function AccountSignOut() {
  const [error, setError] = useState("");
  return <div><button className="ui-button ui-button-secondary" type="button" onClick={async () => {
    try { await send("logout", "POST"); location.assign(new URL("/account", location.origin)); }
    catch (failure) { setError(failure.message); }
  }}>Sign out</button>{error && <p role="alert" className="mt-2 text-sm">{error}</p>}</div>;
}

function AccountProfile() {
  const [profile, setProfile] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [message, setMessage] = useState("");
  const [status, setStatus] = useState("loading");
  const [notifications, setNotifications] = useState(null);
  async function load() {
    const [details, active] = await Promise.all([send("profile", "GET"), send("sessions", "GET")]);
    setProfile(details); setSessions(active); setStatus("ready");
  }
  useEffect(() => { void Promise.all([send("profile", "GET"), send("sessions", "GET"), send("notifications", "GET")]).then(([details, active, notices]) => {
    setProfile(details); setSessions(active); setNotifications(notices); setStatus("ready");
  }).catch(() => setStatus("unavailable")); }, []);
  async function action(path, method, payload, signOut = false) {
    try {
      await send(path, method, payload);
      if (signOut) { location.assign(new URL("/account", location.origin)); return; }
      setMessage("Saved.");
      await load();
    } catch (failure) { setMessage(failure.message); }
  }
  if (!profile) return <div className="urban-map-panel">{status === "loading" ? "Loading your account…" : <AccountSignInLink destination="/account?mode=profile" />}</div>;
  return <div className="space-y-4">
    <section className="urban-map-panel">
      <h2 className="text-xl font-semibold">Profile</h2><p className="mt-1 text-sm">{profile.email} · {profile.role}</p>
      <form className="mt-3 space-y-3" onSubmit={(e) => { e.preventDefault(); void action("profile", "PATCH", { name: new FormData(e.currentTarget).get("name") }); }}>
        <label className="block text-sm">Display name<input name="name" defaultValue={profile.display_name} maxLength={100} required className={input} /></label>
        <button className={button}>Save profile</button>
      </form>
    </section>
    <section className="urban-map-panel">
      <h2 className="text-xl font-semibold">Change password</h2>
      <form className="mt-3 space-y-3" onSubmit={(e) => { e.preventDefault(); const form = new FormData(e.currentTarget);
        void action("password-change", "POST", { current_password: form.get("current"), password: form.get("password") }, true); }}>
        <label className="block text-sm">Current password<input name="current" type="password" maxLength={128} autoComplete="current-password" required className={input} /></label>
        <label className="block text-sm">New password<input name="password" type="password" minLength={15} maxLength={128} autoComplete="new-password" required className={input} /></label>
        <button className={button}>Change password and sign out</button>
      </form>
    </section>
    <section className="urban-map-panel">
      <h2 className="text-xl font-semibold">Active sessions</h2>
      <ul className="my-3 space-y-3">{sessions.map((session) => <li key={session.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span>{session.current ? "This session" : "Other session"} · last used <time dateTime={session.last_used_at}>{new Date(session.last_used_at).toLocaleString()}</time></span>
        {!session.current && <button className="ui-button ui-button-secondary" onClick={() => void action(`sessions/${session.id}`, "DELETE")}>Revoke</button>}
      </li>)}</ul>
      <button className="ui-button ui-button-secondary" onClick={() => void action("sessions", "DELETE", null, true)}>Sign out everywhere</button>
    </section>
    {profile.role === "citizen" && <section className="urban-map-panel">
      <h2 className="text-xl font-semibold">Report notifications</h2>
      {notifications?.length === 0 && <p className="text-sm pt-2">No report updates yet.</p>}
      <ul className="my-3 space-y-3">{notifications?.map((notice) => <li key={notice.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <Link className="underline" href={`/reports#report-${notice.report_id}`}>{notice.kind.replaceAll("_", " ")} · {notice.status.replaceAll("_", " ")}</Link>
        {notice.read_at ? <span>Read</span> : <button className="ui-button ui-button-secondary" onClick={async () => {
          try { await send(`notifications/${notice.id}`, "PATCH"); setNotifications(await send("notifications", "GET")); }
          catch (failure) { setMessage(failure.message); }
        }}>Mark read</button>}
      </li>)}</ul>
    </section>}
    {message && <p role="status" className="text-sm">{message}</p>}
  </div>;
}

export default function AccountForm({ mode, next, oauth, localDevelopment }) {
  const token = useRef("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mfa, setMfa] = useState(null);
  const completing = ["activate", "reset"].includes(mode);
  useEffect(() => {
    if (["activate", "reset"].includes(mode) && location.hash) {
      token.current = location.hash.slice(1);
      history.replaceState(history.state, "", location.pathname + location.search);
    }
  }, [mode]);
  if (mode === "profile") return <AccountProfile />;
  async function submit(event) {
    event.preventDefault();
    setBusy(true); setError(""); setMessage("");
    try {
      const fields = Object.fromEntries(new FormData(event.currentTarget));
      const payload = mfa ? { code: fields.code, token: mfa.challenge }
        : completing ? { ...fields, token: token.current } : fields;
      const reply = await send(mfa ? "mfa" : completing ? `password/${mode}` : mode, "POST", payload);
      if (reply.mfa_required) setMfa(reply);
      else if (reply.signed_in) location.assign(next);
      else setMessage(reply.message);
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  return <section className="urban-map-panel max-w-xl">
    <h2 className="text-2xl font-semibold">{mfa ? "Authenticator verification" : headings[mode]}</h2>
    {mode === "register" && <p className="mt-2 text-sm text-muted-foreground">Open your verification link to set your password.</p>}
    {localDevelopment && ["register", "forgot"].includes(mode) && <p className="mt-2 text-sm text-muted-foreground">
      Development email is saved on this computer. Run <code>scripts/start_local_api.ps1 -DeliverAccountMail</code> from the project root if the worker is stopped, then open the message in <code>data/private/account-mail</code> or your configured mail folder.
    </p>}
    <form className="mt-5 space-y-4" onSubmit={submit}>
      {mfa ? <>
        {mfa.enrollment_key && <p className="break-all text-sm">Add this setup key to your authenticator app <code className="block text-primary">{mfa.enrollment_key}</code></p>}
        <label className="block text-sm">Authenticator code<input name="code" inputMode="numeric" pattern="[0-9]{6}" autoComplete="one-time-code" required className={input} /></label>
      </> : <>
        {mode === "register" && <label className="block text-sm">Display name<input name="name" autoComplete="name" maxLength={100} required className={input} /></label>}
        {!completing && <label className="block text-sm">Email<input name="email" type="email" autoComplete="email" maxLength={254} required className={input} /></label>}
        {(mode === "login" || completing) && <label className="block text-sm">Password<input name="password" type="password" maxLength={128}
          minLength={completing ? 15 : 1} autoComplete={completing ? "new-password" : "current-password"} required className={input} /></label>}
      </>}
      <button className={button} disabled={busy}>{busy ? "Working…" : mfa ? "Verify code" : headings[mode]}</button>
    </form>
    {error && <p role="alert" className="mt-3 text-sm text-red-900">{error}</p>}
    {message && <p role="status" className="mt-3 text-sm">{message}</p>}
    <nav className="mt-4 flex flex-wrap gap-4 text-sm underline" aria-label="Account options">
      {mode !== "login" && <Link href="/account">Sign in</Link>}
      {mode === "login" && !mfa && <><Link href="/account?mode=register">Create an account</Link><Link href="/account?mode=forgot">Forgot password</Link>
        {oauth === "configured" && <button className="underline" type="button" onClick={() => location.assign(new URL("/api/account/google/start", location.origin))}>Continue with Google</button>}</>}
    </nav>
    {mode === "login" && !mfa && localDevelopment && oauth === "failed" && <p className="mt-2 text-sm text-muted-foreground">
      Google sign-in is temporarily unavailable.
    </p>}
  </section>;
}
