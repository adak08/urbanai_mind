"use client";

import { useActionState, useState } from "react";
import { reviewMaintenanceFeedback } from "./actions";

export default function FeedbackReviewForm({ feedback }) {
  const [decision, setDecision] = useState("reviewed");
  const [state, submit, pending] = useActionState(reviewMaintenanceFeedback, null);
  if (state?.saved) return <p role="status" className="mt-3 text-sm">Review saved.</p>;
  return <form action={submit} className="mt-3 space-y-2 text-sm">
    <input type="hidden" name="feedback" value={feedback.id} />
    <label className="block">Decision
      <select name="decision" value={decision} onChange={(event) => setDecision(event.target.value)}
        className="ml-2 rounded border border-stone-400 p-1">
        <option value="reviewed">Record review</option>
        {feedback.can_reopen && <option value="reopened">Reopen task</option>}
      </select>
    </label>
    <label className="block">Review reason
      <textarea name="note" required maxLength={500} rows={2} className="mt-1 block w-full rounded border border-stone-400 p-2" />
    </label>
    {decision === "reopened" && <label className="block">Reviewed evidence or field notes
      <textarea name="evidence" required maxLength={500} rows={2} className="mt-1 block w-full rounded border border-stone-400 p-2" />
    </label>}
    {state?.error && <p role="alert" className="text-red-900">{state.error}</p>}
    <button disabled={pending} className="rounded bg-emerald-900 px-3 py-1.5 font-semibold text-white disabled:opacity-50">
      {pending ? "Saving…" : "Save review"}
    </button>
  </form>;
}
