"use client";

import { useActionState } from "react";
import { decideIncident } from "../actions";

export default function IncidentDecisionForm({ report, candidate, requestId }) {
  const [state, action, pending] = useActionState(decideIncident, null);
  const decision = candidate ? "link" : report.incident_id ? "unlink" : "create";
  return (
    <form action={action} className="mt-4 border-t border-stone-200 pt-3">
      <fieldset disabled={pending} className="space-y-2">
        <input type="hidden" name="reportId" value={report.id} />
        <input type="hidden" name="requestId" value={requestId} />
        <input type="hidden" name="reportVersion" value={report.incident_version} />
        <input type="hidden" name="decision" value={decision} />
        {candidate && <>
          <input type="hidden" name="candidateId" value={candidate.id} />
          <input type="hidden" name="candidateVersion" value={candidate.incident_version} />
        </>}
        <label className="block text-sm font-medium">
          {candidate ? "Reason these reports describe the same issue"
            : decision === "create" ? "Reason this report should be tracked as a standalone incident"
              : "Reason for removing this report from the incident"}
          <textarea name="reason" required maxLength={500} rows={2} className="mt-1 block w-full rounded-md border border-stone-400 px-3 py-2" />
        </label>
        <button type="submit" className="rounded-md border border-emerald-900 px-3 py-2 text-sm font-semibold text-emerald-950 disabled:opacity-60">
          {pending ? "Saving…" : candidate ? "Link reports" : decision === "create" ? "Create standalone incident" : "Unlink selected report"}
        </button>
        {state?.error && <p role="alert" className="text-sm text-red-800">{state.error}</p>}
        {state?.saved && <p role="status" className="text-sm text-emerald-900">Incident decision saved.</p>}
      </fieldset>
    </form>
  );
}
