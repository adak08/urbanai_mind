import { randomUUID } from "node:crypto";
import { ClipboardPenLine } from "lucide-react";
import { loadReportPage } from "./api";
import { signOut } from "./actions";
import { ReportDetails, ReportPagination } from "./report-details";
import ReportForm, { ReportSignIn } from "./report-form";
import MaintenanceFeedbackForm from "./maintenance-feedback-form";
import WorkspaceHeading from "../workspace-heading";

export const metadata = { title: "Citizen reporting | UrbanMind AI" };
export const dynamic = "force-dynamic";

function ReportList({ reports, page, hasMore }) {
  return (
    <section aria-labelledby="my-reports-title" className="min-w-0 rounded-xl border border-stone-300 bg-white p-5 sm:p-6">
      <h2 id="my-reports-title" className="text-xl font-semibold">My reports</h2>
      {reports === null && <p role="status" className="mt-3 text-sm text-stone-700">Your report list is temporarily unavailable. Reload to try again.</p>}
      {reports?.length === 0 && (
        <p className="mt-3 text-sm text-stone-700">{page === 1 ? "You have no submitted reports yet." : "There are no reports on this page."}</p>
      )}
      {!!reports?.length && (
        <ul className="mt-3 divide-y divide-stone-200">
          {reports.map((report) => (
            <li key={report.id} id={`report-${report.id}`} className="scroll-mt-4 py-4 first:pt-0 last:pb-0">
              <ReportDetails report={report} />
              {report.maintenance?.feedback && <p className="mt-2 text-sm">
                Feedback · {report.maintenance.feedback.outcome === "resolved" ? "issue resolved" : "issue still present"} · {report.maintenance.feedback.decision === "reopened"
                  ? "task reopened by an official" : report.maintenance.feedback.decision === "reviewed" ? "reviewed" : "awaiting official review"}
              </p>}
              {report.maintenance?.status === "closed" && report.maintenance.feedback?.closure_version !== report.maintenance.version &&
                <MaintenanceFeedbackForm key={report.maintenance.version} reportId={report.id} version={report.maintenance.version} />}
            </li>
          ))}
        </ul>
      )}
      <ReportPagination page={page} hasMore={hasMore} path="/reports" label="My reports pages" />
    </section>
  );
}

export default async function ReportsPage({ searchParams }) {
  const { page: requestedPage } = await searchParams;
  const { reports, page, signedIn, expired, hasMore } = await loadReportPage("/api/me/reports", requestedPage);

  return (
    <div className="min-h-screen bg-[#f7f7f2] text-stone-950">
      <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8 sm:py-10">
        <WorkspaceHeading title="Chandigarh citizen reporting" description="Report an issue, track its review, and share maintenance feedback." icon={ClipboardPenLine}>
          {signedIn && <form action={signOut}><button type="submit" className="ui-button ui-button-secondary">Sign out</button></form>}
        </WorkspaceHeading>
        {signedIn ? (
          <div className="grid min-w-0 gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <ReportForm initialDraft={randomUUID()} />
            <ReportList reports={reports} page={page} hasMore={hasMore} />
          </div>
        ) : <ReportSignIn expired={expired} />}
      </main>
    </div>
  );
}
