import Link from "next/link";
import { randomUUID } from "node:crypto";
import { ShieldCheck } from "lucide-react";
import WorkspaceHeading from "../../workspace-heading";
import { signOut } from "../actions";
import { loadReportPage } from "../api";
import { ReportDetails, ReportPagination } from "../report-details";
import { ReportSignIn } from "../report-form";
import ReviewForm from "./review-form";
import InspectionForm from "./inspection-form";

export const metadata = { title: "Official report review | UrbanMind AI" };
export const dynamic = "force-dynamic";

export default async function OfficialReports({ searchParams }) {
  const { page: requestedPage } = await searchParams;
  const { reports, page, signedIn, expired, hasMore } = await loadReportPage("/api/reports", requestedPage);

  return (
    <div className="min-h-screen bg-[#f7f7f2] text-stone-950">
      <main className="mx-auto max-w-5xl px-5 py-8 sm:px-8">
        <WorkspaceHeading title="Official report review" description="Verify submissions, compare duplicates, and prioritize inspections." icon={ShieldCheck}>
          {signedIn && <form action={signOut}>
            <input type="hidden" name="area" value="official" />
            <button type="submit" className="ui-button ui-button-secondary">Sign out</button>
          </form>}
        </WorkspaceHeading>
        {signedIn ? (
          <section aria-labelledby="queue-title">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="queue-title" className="text-xl font-semibold">Chandigarh review queue</h2>
              <Link href="/reports/official/map" prefetch={false} className="text-sm font-medium text-emerald-900 underline">Open report map</Link>
              <Link href="/reports/official/priority" prefetch={false} className="text-sm font-medium text-emerald-900 underline">Inspection priority</Link>
              <Link href="/reports/official/maintenance" prefetch={false} className="text-sm font-medium text-emerald-900 underline">Maintenance</Link>
              <Link href="/reports/official/maintenance#citizen-feedback" prefetch={false} className="text-sm font-medium text-emerald-900 underline">Citizen feedback</Link>
              <Link href="/reports/official/alerts" prefetch={false} className="text-sm font-medium text-emerald-900 underline">Alert review</Link>
            </div>
            {reports === null && <p role="status" className="mt-3 text-sm text-stone-700">The review queue is temporarily unavailable. Reload to try again.</p>}
            {reports?.length === 0 && <p className="mt-3 text-sm text-stone-700">There are no reports on this page.</p>}
            <ul className="mt-4 space-y-4">
              {reports?.map((report) => (
                <li key={report.id} className="rounded-xl border border-stone-300 bg-white p-5">
                  <ReportDetails report={report} />
                  <Link href={`/reports/official/${report.id}/nearby`} prefetch={false}
                    className="mt-3 inline-block text-sm font-medium text-emerald-900 underline">
                    Compare nearby reports or view incident history
                  </Link>
                  {["unverified", "needs_information"].includes(report.verification_status) && <ReviewForm report={report} />}
                  {report.status === "submitted" && report.verification_status === "verified" && report.location &&
                    report.category && report.category !== "other" && <InspectionForm reportId={report.id} requestId={randomUUID()} />}
                </li>
              ))}
            </ul>
            <ReportPagination page={page} hasMore={hasMore} path="/reports/official" label="Review queue pages" />
          </section>
        ) : <ReportSignIn expired={expired} official />}
      </main>
    </div>
  );
}
