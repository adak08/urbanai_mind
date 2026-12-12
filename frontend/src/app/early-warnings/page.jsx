import Link from "next/link";
import { Activity, Bell, ChevronRight } from "lucide-react";
import WorkspaceHeading from "../workspace-heading";
import { MotionEntry } from "../motion-entry";

export const metadata = { title: "Early Warning Center | UrbanMind AI" };

export default async function EarlyWarnings() {
  let current;
  try {
    const response = await fetch(new URL("/api/cities/IN-CH/early-warnings",
      process.env.API_BASE_URL ?? "http://127.0.0.1:8000"), {
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000),
    });
    if (response.ok) current = await response.json();
  } catch {
    // The rest of the pilot stays available during a monitoring outage.
  }
  return (
    <main className="mx-auto max-w-4xl px-5 py-8 text-stone-950">
      <WorkspaceHeading title="Early Warning Center" description="Review published signals from monitored stations and city sources." icon={Bell}>
        <Link href="/reports/official/alerts" prefetch={false} className="ui-button ui-button-secondary">Official alert review <ChevronRight size={16} /></Link>
      </WorkspaceHeading>
      <p className="mt-2 text-sm text-stone-700">{current?.coverage ?? "Warning data is unavailable."}</p>
      {current?.alerts.length === 0 && <div className="urban-empty-panel"><Activity size={21} className="text-primary" />
        <p>No active warnings from the monitored sources.</p></div>}
      <ul className="mt-5 space-y-4">
        {current?.alerts.map((warning) => (
          <li key={warning.id}><MotionEntry className="rounded-lg border border-stone-300 bg-white p-4">
            <h2 className="font-semibold">{warning.evidence.station} PM2.5 statistical signal</h2>
            <p className="mt-2 text-sm">{warning.evidence.value} {warning.evidence.unit} at {warning.occurred_at}</p>
            <p className="mt-1 text-sm">{warning.evidence.limitation}</p>
            {warning.evidence.recommended_review && <p className="mt-1 text-sm">{warning.evidence.recommended_review}</p>}
            <p className="mt-2 text-sm">
              <a href={warning.evidence.source_url} className="text-emerald-900 underline">{warning.evidence.source}</a>
            </p>
            <Link href={"/copilot?alert=" + warning.id} className="mt-2 inline-block text-sm font-semibold text-emerald-900 underline">
              Investigate with City Copilot
            </Link>
          </MotionEntry></li>
        ))}
      </ul>
    </main>
  );
}
