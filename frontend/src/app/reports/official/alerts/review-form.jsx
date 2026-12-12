"use client";

import { useActionState } from "react";
import { reviewAlert } from "./actions";

export default function AlertReviewForm({ id, acknowledged }) {
  const [state, submit, pending] = useActionState(reviewAlert, null);
  return <form action={submit} className="mt-4 space-y-2 text-sm">
    <input type="hidden" name="alert" value={id} />
    <label className="block">Decision
      <select name="decision" className="ml-2 rounded border border-stone-400 p-1">
        {!acknowledged && <option value="acknowledge">Acknowledge</option>}
        <option value="retract">Retract warning</option>
      </select>
    </label>
    <label className="block">Review reason
      <textarea name="reason" required maxLength={500} rows={2} className="mt-1 block w-full rounded border border-stone-400 p-2" />
    </label>
    {state?.error && <p role="alert" className="text-red-900">{state.error}</p>}
    {state?.saved && <p role="status">Review saved.</p>}
    <button type="submit" disabled={pending} className="rounded bg-emerald-900 px-3 py-1.5 font-semibold text-white disabled:opacity-50">
      {pending ? "Saving…" : "Save review"}
    </button>
  </form>;
}
