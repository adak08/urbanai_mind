import { KeyRound } from "lucide-react";
import { headers } from "next/headers";
import WorkspaceHeading from "../workspace-heading";
import AccountForm from "./account-form";
import LocalAccountRedirect from "./local-account-redirect";
import { accountPublicOrigin, isLocalAccountAlias } from "./session-cookies";

export const metadata = { title: "Your UrbanMind account", referrer: "no-referrer" };

const modes = new Set(["login", "register", "forgot", "activate", "reset", "profile"]);
const destinations = new Set(["/reports", "/reports/official", "/government/admin", "/account?mode=profile"]);

export default async function AccountPage({ searchParams }) {
  const params = await searchParams;
  if (isLocalAccountAlias((await headers()).get("host"))) {
    return <LocalAccountRedirect origin={accountPublicOrigin.origin} />;
  }
  const mode = modes.has(params.mode) ? params.mode : "login";
  const next = destinations.has(params.next) ? params.next : "/account?mode=profile";
  const localDevelopment = (process.env.APP_ENV ?? "development") === "development";
  const apiBase = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  let localMailCapture = false;
  let oauth = "disabled";
  if (mode === "login") {
    oauth = "failed";
    try {
      const url = new URL("/api/account/google/status", apiBase);
      const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(1500) });
      if (response.ok) {
        const status = await response.json();
        if (status.enabled === true) oauth = "configured";
        else if (status.state === "disabled") oauth = "disabled";
      }
    } catch { /* Password sign-in is available during OAuth configuration outages. */ }
  } else if (localDevelopment && ["register", "forgot"].includes(mode)) {
    try {
      const url = new URL("/api/account/mail-mode", apiBase);
      const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(1500) });
      if (response.ok) localMailCapture = (await response.json()).local_capture === true;
    } catch { /* Only show local capture instructions when the backend confirms the mode. */ }
  }
  return <main className="mx-auto max-w-3xl px-4 py-8 sm:px-8">
    <WorkspaceHeading title="UrbanMind account" description="Sign in to report issues or access your workspace." icon={KeyRound} />
    {params.oauth_error === "1" && <p role="alert" className="mb-3 text-sm">Google sign-in could not be completed.</p>}
    <AccountForm key={mode} mode={mode} next={next} oauth={oauth} localDevelopment={localDevelopment} localMailCapture={localMailCapture} />
  </main>;
}
