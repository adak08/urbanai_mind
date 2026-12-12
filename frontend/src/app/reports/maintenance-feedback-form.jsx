"use client";

import { useActionState } from "react";
import { sendMaintenanceFeedback } from "./actions";

export default function MaintenanceFeedbackForm({ reportId, version }) {
  const [state, submit, pending] = useActionState(sendMaintenanceFeedback, null);
  if (state?.saved) return <p role="status" className="mt-2 text-sm">Feedback sent to official review.</p>;
  return <details className="mt-2 text-sm">
    <summary className="cursor-pointer text-emerald-900 underline">Give maintenance feedback</summary>
    <form action={submit} className="mt-2 space-y-2">
      <input type="hidden" name="reportId" value={reportId} />
      <input type="hidden" name="version" value={version} />
      <label className="block">What did you observe?
        <select name="outcome" defaultValue="" required className="ml-2 rounded border border-stone-400 p-1">
          <option value="" disabled>Choose an outcome</option>
          <option value="resolved">Issue resolved</option>
          <option value="still_present">Issue still present</option>
        </select>
      </label>
      <label className="block">Describe what you saw
        <textarea name="note" required maxLength={500} rows={3} className="mt-1 block w-full rounded border border-stone-400 p-2" />
      </label>
      {state?.error && <p role="alert" className="text-red-900">{state.error}</p>}
      <button disabled={pending} className="rounded bg-emerald-900 px-3 py-1.5 font-semibold text-white disabled:opacity-50">
        {pending ? "Sending…" : "Send feedback"}
      </button>
    </form>
  </details>;
}
