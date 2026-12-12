import Link from "next/link";
import { callReportsApi, readReportToken } from "../../api";
import { reportTime } from "../../report-details";
import MaintenanceForm from "./maintenance-form";
import FeedbackReviewForm from "./feedback-review-form";
import { Wrench } from "lucide-react";
import WorkspaceHeading from "../../../workspace-heading";
import EvidenceChart from "../../../evidence-chart";

export const metadata = { title: "Official maintenance | UrbanMind AI" };

export default async function MaintenancePage({ searchParams }) {
  const { scenario, incident, cell } = await searchParams;
  const scenarioId = typeof scenario === "string" && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(scenario) ? scenario : null;
  const draftIncident = typeof incident === "string" && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(incident) ? incident : "";
  const scenarioCell = typeof cell === "string" && /^8[89][0-9a-f]{13}$/.test(cell) ? cell : "";
  const token = await readReportToken();
  const [response, alertsResponse, snapshotResponse, feedbackResponse, summaryResponse] = token ? await Promise.all([
    callReportsApi("/api/maintenance/tasks", token),
    callReportsApi("/api/cities/IN-CH/early-warnings", token),
    scenarioId ? callReportsApi(`/api/maintenance/scenarios/${scenarioId}`, token) : null,
    callReportsApi("/api/maintenance/feedback", token),
    callReportsApi("/api/maintenance/summary", token),
  ]) : [null, null, null, null, null];
  const data = response?.ok ? await response.json() : null;
  const snapshot = snapshotResponse?.ok ? await snapshotResponse.json() : null;
  const warningData = alertsResponse?.ok ? await alertsResponse.json() : null;
  const reports = warningData?.alerts.filter((warning) => warning.category === "verified_report_anomaly") ?? [];
  const feedback = feedbackResponse?.ok ? (await feedbackResponse.json()).feedback : null;
  const summary = summaryResponse?.ok ? await summaryResponse.json() : null;
  return (
    <main className="mx-auto max-w-4xl px-5 py-8">
      <WorkspaceHeading title="Official maintenance" description="Review internal tasks, compare repair scenarios, and act on citizen feedback." icon={Wrench} />
      {summary ? <section className="mt-5 space-y-2" aria-labelledby="maintenance-summary">
        <h2 id="maintenance-summary" className="text-lg font-semibold">Maintenance summary</h2>
        <p className="text-sm text-stone-700">Verified Chandigarh report groups and recorded internal task events. Updated {reportTime(summary.snapshot_at)}.</p>
        <p className="text-sm">The last 30 days recorded {summary.recent_closures} closure events and {summary.recent_reopenings} reopening events. The previous 30 days recorded {summary.previous_closures} closures and {summary.previous_reopenings} reopenings.</p>
        <EvidenceChart title="Recorded task events by 30-day period" variant="maintenance" data={[
          { period: "Previous 30 days", closures: summary.previous_closures, reopenings: summary.previous_reopenings },
          { period: "Last 30 days", closures: summary.recent_closures, reopenings: summary.recent_reopenings },
        ]} />
        {summary.backlog.length > 0 ? <ul className="space-y-1">
          {summary.backlog.map(({ category, unresolved_incidents, awaiting_resolution_review }) => <li key={category} className="text-sm">
            {category.replaceAll("_", " ")} · {unresolved_incidents} unresolved · {awaiting_resolution_review} awaiting resolution review
          </li>)}
        </ul> : <p className="text-sm">No unresolved verified report groups appear in the maintenance records.</p>}
        {summary.backlog.some((item) => item.awaiting_resolution_review > 0) && <p className="text-sm">Review pending resolution evidence in the task list.</p>}
      </section> : data && <p className="mt-5 text-sm" role="status">The maintenance summary is unavailable.</p>}
      {data && <section id="citizen-feedback" className="mt-5 space-y-3">
        <h2 className="text-lg font-semibold">Citizen maintenance feedback</h2>
        {feedback === null && <p role="status" className="text-sm">The feedback queue is unavailable.</p>}
        {feedback?.length === 0 && <p className="text-sm">No feedback awaits review.</p>}
        {feedback?.map((item) => <details className="rounded border border-stone-300 bg-white p-3" key={item.id}>
          <summary className="cursor-pointer text-sm font-semibold">
            {item.outcome === "resolved" ? "Issue resolved" : "Issue still present"} · {item.category?.replaceAll("_", " ") ?? "Uncategorized"} · {reportTime(item.submitted_at)}
          </summary>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm">{item.note}</p>
          <Link className="text-sm text-emerald-900 underline" prefetch={false} href={`/reports/official/${item.report_id}/nearby`}>View original report and incident history</Link>
          <FeedbackReviewForm feedback={item} />
        </details>)}
      </section>}
      {reports.length > 0 && <section className="mt-4 rounded-lg border border-amber-800 p-4">
        <h2 className="font-semibold">Verified report activity warnings</h2>
        <ul className="mt-2 space-y-2">
          {reports.map((warning) => <li key={warning.id} className="text-sm">
            {warning.incident_category.replaceAll("_", " ")} · {warning.cell_id} · {warning.evidence.value} distinct verified groups
            <Link href={"/copilot?alert=" + warning.id + "&kind=reports&cell=" + warning.cell_id}
              className="ml-2 font-semibold text-emerald-900 underline">Investigate with City Copilot</Link>
          </li>)}
        </ul>
      </section>}
      {data ? <MaintenanceForm key={`${scenarioId}:${draftIncident}:${scenarioCell}`} data={data} snapshot={snapshot}
        draftIncident={draftIncident} scenarioCell={scenarioCell} missingSnapshot={Boolean(scenario && !snapshot)} /> : <p className="mt-3 text-sm text-stone-700">
        {token && response?.status !== 401 && response?.status !== 403
          ? "Maintenance data is unavailable." : "Sign in through Official Review to manage internal tasks."}
      </p>}
    </main>
  );
}
