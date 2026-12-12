import Link from "next/link";
import { redirect } from "next/navigation";
import { callReportsApi, readReportToken } from "../../api";
import ReportCellMap from "./report-cell-map";
import LiveRefresh from "../live-refresh";

export const metadata = { title: "Chandigarh report map | UrbanMind AI" };
export const dynamic = "force-dynamic";

export default async function OfficialReportMap() {
  const token = await readReportToken();
  if (!token) redirect("/reports/official");

  const [response, maintenanceResponse] = await Promise.all([
    callReportsApi("/api/cities/IN-CH/report-cell-counts", token),
    callReportsApi("/api/maintenance/tasks", token),
  ]);
  if (response?.status === 401 || response?.status === 403) redirect("/reports/official");
  const counts = response?.ok ? await response.json().catch(() => null) : null;
  const maintenance = maintenanceResponse?.ok ? await maintenanceResponse.json().catch(() => null) : null;

  return (
    <div className="min-h-screen bg-[#f7f7f2] text-stone-950">
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-5 py-4 sm:px-8">
          <Link href="/reports/official" className="font-semibold text-emerald-950">Official review queue</Link>
          <a href="/reports/official/map" className="text-sm font-medium text-emerald-900 underline">Refresh counts</a>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8">
        <LiveRefresh />
        <h1 className="text-3xl font-semibold tracking-tight">Chandigarh report map</h1>
        <p className="mt-2 max-w-3xl text-sm text-stone-700">
          Counts of citizen submissions by H3 detail cell and review status. Multiple reports can refer to the same issue.
        </p>
        {counts ? <ReportCellMap counts={counts} operational={maintenance?.unresolved_by_cell ?? null} /> : (
          <p className="mt-5 rounded-lg border border-stone-300 bg-white p-4 text-sm text-stone-700" role="status">
            {response?.status === 404 ? "The Chandigarh detail grid has not been loaded." : "Report counts are temporarily unavailable. Refresh to try again."}
          </p>
        )}
      </main>
    </div>
  );
}
