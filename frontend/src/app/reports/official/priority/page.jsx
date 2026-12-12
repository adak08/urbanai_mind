import Link from "next/link";
import { loadReportPage } from "../../api";
import { ReportPagination } from "../../report-details";
import { CATEGORIES } from "../../categories";

export const metadata = { title: "Inspection priority | UrbanMind AI" };

export default async function InspectionPriority({ searchParams }) {
  const filters = await searchParams;
  const cell = typeof filters.cell === "string" && /^8[89][0-9a-f]{13}$/.test(filters.cell) ? filters.cell : "";
  const category = typeof filters.category === "string" && Object.hasOwn(CATEGORIES, filters.category) ? filters.category : "";
  const query = new URLSearchParams({ ...(cell && { cell }), ...(category && { category }) }).toString();
  const suffix = query ? `?${query}` : "";
  const { reports, page, hasMore, signedIn, notFound } = await loadReportPage(`/api/cities/IN-CH/inspection-priority${suffix}`, filters.page);
  return (
    <main className="mx-auto max-w-5xl px-5 py-8 text-stone-950 sm:px-8">
      <Link href="/reports/official" className="text-sm font-medium text-emerald-900 underline">Official report review</Link>
      <h1 className="mt-3 text-3xl font-semibold tracking-tight">Chandigarh inspection priority</h1>
      {!signedIn && <p className="mt-4">Sign in from the official report review page to open the queue.</p>}
      {signedIn && <form className="mt-4 flex flex-wrap items-end gap-3" action="/reports/official/priority">
        <label className="grid gap-1 text-sm">Category<select name="category" defaultValue={category} className="rounded border border-stone-300 p-2">
          <option value="">All categories</option>
          {Object.entries(CATEGORIES).filter(([key]) => key !== "other").map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label className="grid gap-1 text-sm">H3 cell<input name="cell" defaultValue={cell} pattern="8[89][0-9a-f]{13}" className="rounded border border-stone-300 p-2" /></label>
        <button className="rounded bg-emerald-950 px-3 py-2 text-sm text-white">Filter</button>
        {cell && <Link className="py-2 text-sm underline" href={`/reports/official/maintenance?cell=${cell}#what-if`}>Simulate repairs in this cell</Link>}
      </form>}
      {signedIn && reports === null && <p role="status" className="mt-4">{notFound ? "This H3 cell is outside the loaded grid." : "Inspection priority is temporarily unavailable."}</p>}
      {reports?.length === 0 && <p className="mt-4">There are no eligible verified reports on this page.</p>}
      {reports?.length > 0 && (
        <>
          <p className="mt-3 text-sm text-stone-700">
            Provisional scores use reviewed severity (60 points), facility proximity within 500 m (25 points),
            and time since the oldest verified submission, capped at 30 days (15 points).
          </p>
          <ul className="my-5 space-y-4">
            {reports.map((item) => (
              <li key={item.report_id} className="rounded-xl border border-stone-300 bg-white p-5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <Link href={`/reports/official/${item.report_id}/nearby`} className="font-semibold text-emerald-900 underline">
                    {item.category.replaceAll("_", " ")}
                  </Link>
                  <span className="font-semibold">{item.score === null ? "Score N/A" : `${item.score} / 100`}</span>
                </div>
                {item.incident_id && <Link className="text-sm underline" href={`/reports/official/maintenance?incident=${item.incident_id}#draft`}>Prepare maintenance draft</Link>}
                <p className="mt-2 text-sm">
                  {item.incident_id ? "Linked incident" : "Individual report"} · Severity {item.severity ?? "N/A"} ·{" "}
                  {item.unresolved_days.toFixed(1)} days since first verified report submission
                </p>
                <p className="mt-2 text-sm">
                  {item.facility_status === "identified" && `${item.facility_name} · ${Math.round(item.facility_distance_m)} m from reviewed pin`}
                  {item.facility_status === "none_within_500m" && "No critical facility in the reviewed 500 m area"}
                  {item.facility_status === "unknown" && "Facility proximity N/A"}
                </p>
                {item.facility_source && <p className="text-sm text-stone-700">Facility source · {item.facility_source}</p>}
                {item.reason && <p className="mt-2 text-sm">Review evidence · {item.reason}</p>}
                {item.reviewed_at && <p className="mt-1 text-sm text-stone-700">Reviewed {new Date(item.reviewed_at).toISOString().slice(0, 16).replace("T", " ")} UTC</p>}
              </li>
            ))}
          </ul>
          <ReportPagination page={page} hasMore={hasMore} path={`/reports/official/priority${suffix}`} label="Inspection priority pages" />
        </>
      )}
    </main>
  );
}
