"use client";

import { useActionState } from "react";
import { m } from "motion/react";
import Link from "next/link";
import ScenarioMap from "../../../scenario-map";
import { maintenanceAction } from "./actions";
import EvidenceTimeline from "../../../evidence-timeline";

const NEXT_STATUS = {
  assigned: ["in_progress"], in_progress: ["resolution_pending"], resolution_pending: ["closed", "in_progress"],
  closed: ["reopened"], reopened: ["in_progress"],
};
const INPUT = "mt-1 block w-full rounded border border-stone-400 px-2 py-1.5";
const BUTTON = "ui-button ui-button-primary disabled:opacity-50";

export default function MaintenanceForm({ data, snapshot, missingSnapshot, draftIncident, scenarioCell }) {
  const [state, submit, pending] = useActionState(maintenanceAction, null);
  const [scenarioState, submitScenario, scenarioPending] = useActionState(maintenanceAction, null);
  const displayedSnapshot = scenarioState?.result ?? snapshot;
  return <>
    <section id="what-if" className="mt-5 rounded-lg border border-stone-300 bg-white p-4">
      <h2 className="font-semibold">What-if repairs</h2>
      <form action={submitScenario} className="mt-3 space-y-3">
        <input type="hidden" name="action" value="scenario" />
        <label className="block text-sm">Number of highest-priority incidents
          <input type="number" name="count" min={1} max={25} defaultValue={1} required className={INPUT} />
        </label>
        <label className="block text-sm">H3 cell (optional)<input name="cell" defaultValue={scenarioCell} className={INPUT} /></label>
        <button className={BUTTON} disabled={scenarioPending}>Run scenario</button>
      </form>
      {scenarioState?.error && <p role="alert" className="mt-3 text-sm text-red-900">{scenarioState.error}</p>}
      {displayedSnapshot ? <m.div key={displayedSnapshot.scenario_id} className="mt-4 space-y-3" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
        <ScenarioMap scenario={displayedSnapshot} />
        <Link prefetch={false} href={`?scenario=${displayedSnapshot.scenario_id}`} className="text-sm underline">Open saved scenario</Link>
      </m.div> : missingSnapshot && <p role="status" className="mt-3 text-sm">The requested scenario is unavailable to this account.</p>}
    </section>
    <section id="draft" className="mt-5 rounded-lg border border-stone-300 bg-white p-4">
      <h2 className="font-semibold">Maintenance draft</h2>
      <form action={submit} className="mt-3 space-y-3">
        <input type="hidden" name="action" value="draft" />
        <label className="block text-sm">Verified incident ID<input name="incident" defaultValue={draftIncident} required className={INPUT} /></label>
        <button className={BUTTON} disabled={pending}>Prepare draft</button>
      </form>
      {state?.action === "draft" && <div className="mt-4 space-y-3 text-sm">
        <p>{state.result.category.replaceAll("_", " ")} · priority {state.result.priority ?? "N/A"} · {state.result.suggested_action}</p>
        <p>{state.result.limitation}</p>
        <form action={submit} className="space-y-3">
          <input type="hidden" name="action" value="approve" />
          <input type="hidden" name="incident" value={state.result.incident_id} />
          <label className="block">Reason<input name="reason" required maxLength={500} className={INPUT} /></label>
          <label className="flex gap-2"><input type="checkbox" name="approved" required /> I approve creating this internal task.</label>
          <button className={BUTTON} disabled={pending}>Approve and assign to me</button>
        </form>
      </div>}
    </section>
    {state?.error && <p role="alert" className="mt-4 text-sm text-red-900">{state.error}</p>}
    {["approve", "transition"].includes(state?.action) && <p role="status" className="mt-4 text-sm">Internal task {state.result.status.replaceAll("_", " ")}.</p>}
    <section className="mt-6">
      <h2 className="font-semibold">Internal tasks</h2>
      {data.tasks.length === 0 && <p className="mt-2 text-sm text-stone-700">No internal tasks yet.</p>}
      <ul className="mt-3 space-y-4">
        {data.tasks.map((task) => <li key={task.id} className="rounded-lg border border-stone-300 bg-white p-4">
          <p className="text-sm font-semibold">{task.status.replaceAll("_", " ")} · {task.incident_id}</p>
          {task.recent_events?.length > 0 && <details className="mt-2 text-sm">
            <summary className="font-medium text-emerald-900">Task history</summary>
            <EvidenceTimeline entries={task.recent_events.map((event) => ({
              id: event.version, title: event.next_status.replaceAll("_", " "), at: event.occurred_at, detail: event.reason,
            }))} />
          </details>}
          <form action={submit} className="mt-3 space-y-3">
            <input type="hidden" name="action" value="transition" />
            <input type="hidden" name="task" value={task.id} />
            <input type="hidden" name="version" value={task.version} />
            <label className="block text-sm">New status
              <select name="status" className={INPUT}>
                {NEXT_STATUS[task.status]?.map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}
              </select>
            </label>
            <label className="block text-sm">Reason<input name="reason" maxLength={500} required className={INPUT} /></label>
            <label className="block text-sm">Field or review evidence<textarea name="evidence" maxLength={500} className={INPUT} /></label>
            <button className={BUTTON} disabled={pending}>Save status</button>
          </form>
        </li>)}
      </ul>
    </section>
    {data.unresolved_by_cell.length > 0 && <details className="mt-6">
      <summary className="cursor-pointer font-semibold">Unresolved canonical incidents by H3 cell</summary>
      <ul className="mt-2 space-y-1 text-sm">
        {data.unresolved_by_cell.map((cell) => <li key={cell.h3_id}>{cell.h3_id} · {cell.unresolved_incidents}</li>)}
      </ul>
    </details>}
  </>;
}
