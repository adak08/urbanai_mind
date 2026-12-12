import Link from "next/link";
import { CATEGORIES } from "./categories";
import EvidenceTimeline from "../evidence-timeline";

const istTime = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" });
const verificationLabels = {
  unverified: "Unverified", needs_information: "Needs information", verified: "Verified", rejected: "Rejected",
};

export function reportTime(value) {
  return <time dateTime={value}>{istTime.format(new Date(value))} IST</time>;
}

export function ReportDetails({ report }) {
  return <>
    <p className="text-sm font-semibold text-stone-800">
      {report.status === "submitted" ? "Submitted" : report.status} · {verificationLabels[report.verification_status] ?? report.verification_status}
    </p>
    <p className="mt-1 text-xs text-stone-700">{reportTime(report.submitted_at)}</p>
    {report.category && <p className="mt-2 text-sm font-medium">{CATEGORIES[report.category]}</p>}
    <p className="mt-1 whitespace-pre-wrap break-words text-sm">{report.description}</p>
    <Link prefetch={false} className="mt-1 inline-block text-sm underline" href={`/copilot?report=${report.id}`}>
      Review status in Copilot
    </Link>
    {report.review_reason && <p className="mt-2 break-words text-sm text-stone-800"><strong>Official review:</strong> {report.review_reason}</p>}
    {report.maintenance && <p className="mt-2 text-sm text-stone-800">
      <strong>Maintenance</strong> · {report.maintenance.status.replaceAll("_", " ")} · {reportTime(report.maintenance.updated_at)}
    </p>}
    <details className="mt-2 text-sm">
      <summary className="cursor-pointer text-emerald-900 underline">Report details</summary>
      <dl className="mt-2 space-y-2 text-stone-700">
        <div><dt className="text-xs font-semibold">Report ID</dt><dd className="break-all font-mono">{report.id}</dd></div>
        {report.observed_at && <div><dt className="text-xs font-semibold">Observed at</dt><dd>{reportTime(report.observed_at)}</dd></div>}
        {report.has_photo && (
          <div><dt className="text-xs font-semibold">Photo</dt><dd><a target="_blank" rel="noreferrer" className="text-emerald-900 underline" href={`/reports/media/${report.id}`}>View private photo</a></dd></div>
        )}
        {report.location && (
          <div>
            <dt className="text-xs font-semibold">Confirmed {report.location.source === "gps" ? "GPS" : "manual"} pin (latitude, longitude)</dt>
            <dd>{report.location.latitude.toFixed(6)}, {report.location.longitude.toFixed(6)}</dd>
            {report.location_accuracy_m !== null && <dd className="text-xs">Device accuracy: about {Math.round(report.location_accuracy_m)} m</dd>}
          </div>
        )}
        {/^89[0-9a-f]{13}$/.test(report.h3_id ?? "") && <div>
          <dt className="text-xs font-semibold">Pilot map cell</dt>
          <dd><Link prefetch={false} className="underline" href={`/copilot?cell=${report.h3_id}`}>Explore this report’s cell in Copilot</Link></dd>
          <dd><Link prefetch={false} className="underline" href={`/?cell=${report.h3_id}#digital-twin`}>Open the H3 cell in the digital twin</Link></dd>
        </div>}
      </dl>
      <EvidenceTimeline label="Report history" entries={[
        { id: "submitted", title: "Submission recorded", at: report.submitted_at },
        ...(report.maintenance ? [{ id: "maintenance", title: "Maintenance " + report.maintenance.status.replaceAll("_", " "),
          at: report.maintenance.updated_at }] : []),
      ]} />
    </details>
  </>;
}

export function ReportPagination({ page, hasMore, path, label }) {
  const separator = path.includes("?") ? "&" : "?";
  if (page <= 1 && !hasMore) return null;
  return (
    <nav aria-label={label} className="mt-4 flex flex-wrap items-center gap-4 border-t border-stone-200 pt-3 text-sm">
      {page > 1 && <Link className="text-emerald-900 underline" href={`${path}${separator}page=${page - 1}`}>Previous page</Link>}
      <span>Page {page}</span>
      {hasMore && <Link className="text-emerald-900 underline" href={`${path}${separator}page=${page + 1}`}>Next page</Link>}
    </nav>
  );
}
