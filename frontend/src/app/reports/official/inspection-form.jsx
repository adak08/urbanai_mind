"use client";

import { useActionState, useState } from "react";
import { reviewInspection } from "../actions";

export default function InspectionForm({ reportId, requestId }) {
  const [result, action, pending] = useActionState(reviewInspection, null);
  const [facilityStatus, setFacilityStatus] = useState("unknown");
  const input = "mt-1 block w-full rounded-md border border-stone-400 bg-white px-3 py-2";
  return (
    <details className="mt-4 border-t border-stone-200 pt-3 text-sm">
      <summary className="cursor-pointer font-semibold">Record inspection evidence</summary>
      <form action={action} className="mt-3">
        <fieldset disabled={pending} className="space-y-3">
          <input type="hidden" name="reportId" value={reportId} />
          <input type="hidden" name="requestId" value={requestId} />
          <label className="block">
            Reviewed severity
            <select name="severity" required defaultValue="" className={input}>
              <option value="">Choose a severity</option>
              <option value="low">Low · Minor defect with passage available</option>
              <option value="moderate">Moderate · Material impairment to normal use</option>
              <option value="high">High · Serious hazard or usable route blocked</option>
            </select>
          </label>
          <label className="block">
            Evidence and reason
            <textarea className={input} name="reason" required maxLength={500} rows={2} />
          </label>
          <label className="block">
            Critical facility within 500 m
            <select name="facilityStatus" className={input} value={facilityStatus}
              onChange={(event) => setFacilityStatus(event.target.value)}>
              <option value="unknown">Unknown</option>
              <option value="identified">Identified from reviewed evidence</option>
              <option value="none_within_500m">None in the reviewed 500 m area</option>
            </select>
          </label>
          {facilityStatus === "identified" && (
            <div className="grid gap-3 sm:grid-cols-3">
              <label>Facility name<input className={input} name="facilityName" required maxLength={500} /></label>
              <label>Latitude<input className={input} name="latitude" type="number" step="any" min="-90" max="90" required /></label>
              <label>Longitude<input className={input} name="longitude" type="number" step="any" min="-180" max="180" required /></label>
            </div>
          )}
          {facilityStatus !== "unknown" && (
            <label className="block">
              Source and review date for the facility or area coverage
              <input className={input} name="facilitySource" required maxLength={500} />
            </label>
          )}
          {result?.error && <p role="alert" className="text-red-800">{result.error}</p>}
          {result?.saved && <p role="status" className="text-emerald-900">Inspection evidence saved.</p>}
          <button className="rounded-md bg-emerald-900 px-3 py-2 font-semibold text-white disabled:opacity-60" type="submit">
            {pending ? "Saving…" : "Save evidence"}
          </button>
        </fieldset>
      </form>
    </details>
  );
}
