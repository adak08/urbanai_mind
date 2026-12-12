"use client";

import { useActionState } from "react";
import { reviewReport } from "../actions";

export default function ReviewForm({ report }) {
  const [state, action, pending] = useActionState(reviewReport, null);
  return (
    <form action={action} className="mt-4 border-t border-stone-200 pt-3">
      <fieldset disabled={pending} className="min-w-0 space-y-3">
        <legend className="text-sm font-semibold">Review decision</legend>
        <input type="hidden" name="reportId" value={report.id} />
        <input type="hidden" name="expectedStatus" value={report.verification_status} />
        <label className="block text-sm font-medium">
          Decision
          <select name="decision" required defaultValue="" className="mt-1 block w-full max-w-xs rounded-md border border-stone-400 bg-white px-3 py-2">
            <option value="">Choose a decision</option>
            {report.verification_status === "unverified" && <option value="needs_information">Needs information</option>}
            <option value="verified">Verified</option>
            <option value="rejected">Rejected</option>
          </select>
        </label>
        <label className="block text-sm font-medium">
          Reason (visible to the citizen)
          <textarea name="reason" required maxLength={500} rows={2} className="mt-1 block w-full rounded-md border border-stone-400 bg-white px-3 py-2" />
        </label>
        {state?.error && <p role="alert" className="text-sm text-red-800">{state.error}</p>}
        {state?.saved && <p role="status" className="text-sm text-emerald-900">Review saved.</p>}
        <button type="submit" className="rounded-md bg-emerald-900 px-3 py-2 text-sm font-semibold text-white disabled:opacity-60">
          {pending ? "Saving…" : "Save review"}
        </button>
      </fieldset>
    </form>
  );
}
