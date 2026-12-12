import { randomUUID } from "node:crypto";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { callReportsApi, readReportToken } from "../../../api";
import { ReportDetails } from "../../../report-details";
import IncidentDecisionForm from "../../incident-decision-form";

export const metadata = { title: "Compare nearby reports | UrbanMind AI" };
export const dynamic = "force-dynamic";

const unavailable = {
  missing_pin: "This report needs a confirmed pin before nearby reports can be checked.",
  missing_category: "This report needs a specific category before nearby reports can be checked.",
  inactive: "Nearby comparisons are available for active reports.",
};
const reviewTime = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });

export default async function NearbyReports({ params }) {
  const token = await readReportToken();
  if (!token) redirect("/reports/official");
  const { reportId } = await params;
  if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(reportId)) notFound();
  const response = await callReportsApi(`/api/reports/${reportId}/nearby`, token);
  if (response?.status === 401 || response?.status === 403) redirect("/reports/official");
  if (response?.status === 404) notFound();
  const comparison = response?.ok ? await response.json().catch(() => null) : null;

  return (
    <main className="min-h-screen bg-[#f7f7f2] text-stone-950">
      <div className="mx-auto max-w-5xl px-5 py-8 sm:px-8">
        <Link href="/reports/official" className="text-sm font-medium text-emerald-900 underline">Official review queue</Link>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight">Compare nearby reports</h1>
        {comparison ? (
          <div className="mt-5 grid items-start gap-5 md:grid-cols-2">
            <section className="rounded-xl border border-stone-300 bg-white p-5" aria-labelledby="source-report">
              <h2 id="source-report" className="mb-3 text-lg font-semibold">Selected report</h2>
              <ReportDetails report={comparison.report} />
              {comparison.report.incident_id && (
                <>
                  <p className="mt-3 break-all text-sm"><strong>Linked incident</strong> {comparison.report.incident_id}</p>
                  {comparison.report.verification_status === "verified" && <Link className="text-sm underline"
                    href={`/reports/official/maintenance?incident=${comparison.report.incident_id}#draft`}>Prepare an internal maintenance draft</Link>}
                  <IncidentDecisionForm key={comparison.report.incident_version} report={comparison.report} requestId={randomUUID()} />
                </>
              )}
              {!comparison.report.incident_id && comparison.eligibility === "eligible" && comparison.report.verification_status === "verified" &&
                <IncidentDecisionForm key={comparison.report.incident_version} report={comparison.report} requestId={randomUUID()} />}
              <h3 className="mt-5 border-t border-stone-200 pt-3 text-sm font-semibold">Recent incident decisions</h3>
              {comparison.recent_incident_events.length === 0 && (
                <p className="mt-1 text-sm text-stone-700">No link or unlink decisions have been recorded.</p>
              )}
              <ul className="mt-2 space-y-3">
                {comparison.recent_incident_events.map((event) => (
                  <li key={event.request_id} className="break-words text-sm text-stone-800">
                    <p className="font-semibold">{event.action === "create" ? "Created standalone incident" : event.action === "link" ? "Linked reports" : "Unlinked report"}</p>
                    <p>{event.reason}</p>
                    <p className="mt-1 break-all text-xs">Incident {event.incident_id ?? event.previous_incident_id}</p>
                    {event.candidate_id && (
                      <Link href={`/reports/official/${event.report_id === comparison.report.id ? event.candidate_id : event.report_id}/nearby`}
                        prefetch={false} className="text-xs text-emerald-900 underline">
                        View the other report
                      </Link>
                    )}
                    <p className="mt-1 text-xs">
                      <time dateTime={event.occurred_at}>{reviewTime.format(new Date(event.occurred_at))} IST</time>
                      {" · Official "}{event.official_id}
                    </p>
                  </li>
                ))}
              </ul>
            </section>
            <section aria-labelledby="nearby-reports">
              <h2 id="nearby-reports" className="text-lg font-semibold">Nearby candidates</h2>
              {comparison.eligibility === "eligible" ? (
                <p className="mt-1 text-sm text-stone-700">
                  Up to 10 active reports in the same category within {comparison.radius_m} m. Compare the descriptions,
                  timestamps and pin accuracy to assess whether they refer to the same issue. Text similarity alone cannot establish that two pins describe the same defect.
                </p>
              ) : <p className="mt-1 text-sm text-stone-700">{unavailable[comparison.eligibility]}</p>}
              {comparison.eligibility === "eligible" && comparison.candidates.length === 0 && (
                <p className="mt-4 text-sm text-stone-700">No matching reports within the search radius.</p>
              )}
              <ul className="mt-4 space-y-3">
                {comparison.candidates.map((report) => (
                  <li key={report.id} className="rounded-xl border border-stone-300 bg-white p-5">
                    <p className="mb-2 text-sm font-semibold text-emerald-900">{report.distance_m.toFixed(1)} m between pins</p>
                    <ReportDetails report={report} />
                    <p className="mt-3 text-sm text-stone-800">
                      {report.similarity.score === null ? "Text similarity unavailable" :
                        `Concept similarity ${Math.round(report.similarity.score * 100)}%`}
                      {report.similarity.shared_concepts.length > 0 && ` · ${report.similarity.shared_concepts.join(", ")}`}
                    </p>
                    <p className="mt-1 text-sm text-stone-800">
                      {report.embedding ? `Multilingual text similarity ${report.embedding.cosine.toFixed(2)} cosine` :
                        "Multilingual text similarity N/A"}
                    </p>
                    {comparison.report.incident_id && report.incident_id ? (
                      <p className="mt-2 text-sm font-medium">
                        {comparison.report.incident_id === report.incident_id ?
                          "Already linked to the same incident." : "These reports belong to different incidents."}
                      </p>
                    ) : <IncidentDecisionForm key={`${comparison.report.incident_version}:${report.incident_version}`}
                      report={comparison.report} candidate={report} requestId={randomUUID()} />}
                  </li>
                ))}
              </ul>
            </section>
          </div>
        ) : <p role="status" className="mt-5 text-sm text-stone-700">Nearby reports are temporarily unavailable. Reload to try again.</p>}
      </div>
    </main>
  );
}
