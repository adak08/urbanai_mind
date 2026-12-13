import { KeyRound } from "lucide-react";
import WorkspaceHeading from "../workspace-heading";
import AccountForm from "./account-form";

export const metadata = { title: "Your UrbanMind account", referrer: "no-referrer" };

const modes = new Set(["login", "register", "forgot", "activate", "reset", "profile"]);
const destinations = new Set(["/reports", "/reports/official", "/government/admin", "/account?mode=profile"]);

export default async function AccountPage({ searchParams }) {
  const params = await searchParams;
  const mode = modes.has(params.mode) ? params.mode : "login";
  const next = destinations.has(params.next) ? params.next : "/account?mode=profile";
  const localDevelopment = (process.env.APP_ENV ?? "development") === "development";
  let oauth = "disabled";
  if (mode === "login") {
    oauth = "failed";
    try {
      const url = new URL("/api/account/google/status", process.env.API_BASE_URL ?? "http://127.0.0.1:8000");
      const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(1500) });
      if (response.ok) {
        const status = await response.json();
        if (status.enabled === true) oauth = "configured";
        else if (status.state === "disabled") oauth = "disabled";
      }
    } catch { /* Password sign-in is available during OAuth configuration outages. */ }
  }
  return <main className="mx-auto max-w-3xl px-4 py-8 sm:px-8">
    <WorkspaceHeading title="UrbanMind account" description="Sign in to report issues or access your workspace." icon={KeyRound} />
    {params.oauth_error === "1" && <p role="alert" className="mb-3 text-sm">Google sign-in could not be completed.</p>}
    <AccountForm key={mode} mode={mode} next={next} oauth={oauth} localDevelopment={localDevelopment} />
  </main>;
}
