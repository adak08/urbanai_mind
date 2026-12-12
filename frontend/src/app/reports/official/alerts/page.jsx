import Link from "next/link";
import { callReportsApi, readReportToken } from "../../api";
import { reportTime } from "../../report-details";
import AlertReviewForm from "./review-form";
import LiveRefresh from "../live-refresh";
import { ShieldAlert } from "lucide-react";
import WorkspaceHeading from "../../../workspace-heading";
import { MotionEntry } from "../../../motion-entry";
import EvidenceTimeline from "../../../evidence-timeline";

export const metadata = { title: "Official alert review | UrbanMind AI" };

const checks = [
  ["alert_expiry", "Alert expiry", "expired", "expired"],
  ["station_pm25", "Station PM2.5", "recent", "fresh stations"],
  ["report_events", "Report verification events", "processed", "processed"],
  ["verified_reports", "Verified reports", "comparable_scopes", "scopes with sufficient history"],
  ["city_source_refresh", "City source refresh", "staged", "source snapshots checked"],
];

export default async function OfficialAlertReview({ searchParams }) {
  const view = (await searchParams).view === "history" ? "history" : "active";
  const token = await readReportToken();
  const response = token && await callReportsApi(`/api/cities/IN-CH/official-alert-review?view=${view}`, token);
  const data = response?.ok ? await response.json() : null;
  return <main className="mx-auto max-w-4xl space-y-5 px-5 py-8">
    <WorkspaceHeading title="Official alert review" description="Check monitor health, investigate active signals, and review warning history." icon={ShieldAlert} />
    {data ? <>
      <LiveRefresh />
      <section aria-label="Monitoring checks" className="rounded border border-stone-300 p-4">
        <h2 className="font-semibold">Latest monitoring checks</h2>
        <ul className="mt-2 space-y-1 text-sm">
          {checks.map(([name, title, count, unit]) => {
            const check = data.checks.find((item) => item.name === name);
            return <li key={name}>{title} · {check ? <>
              {check.status === "failed" ? "Check failed" : `${check.counts[count]} ${unit}`}
              {check.stale && " · Last check is stale"} · {reportTime(check.checked_at)}
            </> : "No check recorded"}</li>;
          })}
        </ul>
      </section>
      <nav aria-label="Alert status" className="flex gap-4 text-sm font-semibold">
        <Link href="/reports/official/alerts" aria-current={view === "active" ? "page" : undefined} className="underline">Active</Link>
        <Link href="?view=history" aria-current={view === "history" ? "page" : undefined} className="underline">History</Link>
      </nav>
      {!data.alerts.length && <p className="text-sm">No {view === "active" ? "active warnings" : "historical warnings"} recorded.</p>}
      {data.alerts.map((alert) => {
        const reports = alert.category === "verified_report_anomaly";
        const evidence = alert.evidence;
        const reviews = alert.reviews ?? [];
        return <article key={alert.id}><MotionEntry className="space-y-2 rounded-lg border border-stone-300 bg-white p-4">
          <h2 className="font-semibold">{reports ? "Verified report activity" : "Station PM2.5"} · {alert.effective_status}</h2>
          <p className="text-sm">{reports ? alert.cell_id : evidence.station} · {reportTime(alert.occurred_at)}</p>
          <p className="text-sm">{evidence.value} {reports ? `distinct groups · ${alert.incident_category.replaceAll("_", " ")}` : evidence.unit}
            {` · Score ${evidence.score} across ${evidence.comparable_days} comparable days`}</p>
          <p className="text-sm">{evidence.limitation}</p>
          {reports && <p className="text-sm">Currently unresolved verified groups in this cell and category · {alert.current_unresolved_groups ?? "N/A"}</p>}
          {evidence.recommended_review && <p className="text-sm">{evidence.recommended_review}</p>}
          {evidence.source_url && <a href={evidence.source_url} className="block text-sm underline">{evidence.source}</a>}
          <Link prefetch={false} href={`/copilot?alert=${alert.id}${reports ? "&kind=reports" : ""}`} className="block text-sm text-emerald-900 underline">
            Investigate with City Copilot
          </Link>
          {reviews.length > 0 && <EvidenceTimeline label="Alert review history" entries={[
            { id: alert.id, title: "Signal observed", at: alert.occurred_at },
            ...reviews.map((review) => ({ id: `${review.action}-${review.reviewed_at}`, title: review.action,
              at: review.reviewed_at, detail: review.reason })),
          ]} />}
          {view === "active" && <AlertReviewForm id={alert.id} acknowledged={reviews.some(({ action }) => action === "acknowledged")} />}
        </MotionEntry></article>;
      })}
    </> : <p className="text-sm">{!token || [401, 403].includes(response?.status)
      ? "Sign in through Official Review to see the alert queue." : "Alert review is temporarily unavailable."}</p>}
  </main>;
}
