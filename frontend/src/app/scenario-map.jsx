import PilotMap from "./pilot-map";
import { MotionEntry } from "./motion-entry";

export default function ScenarioMap({ scenario }) {
  return <div className="space-y-3">
    <MotionEntry className="urban-scenario">
      <dl aria-label="Hypothetical repair scenario">
        <div><dt>Eligible incidents</dt><dd>{scenario.baseline_count}</dd></div>
        <div><dt>Assumed repairs</dt><dd>{scenario.selected_count}</dd></div>
        <div><dt>Hypothetical remaining</dt><dd>{scenario.remaining_count}</dd></div>
      </dl>
    </MotionEntry>
    <p className="text-sm text-stone-700">
      Snapshot <time dateTime={scenario.snapshot_at}>{scenario.snapshot_at}</time>. {scenario.assumption}
    </p>
    {scenario.affected_cells.length > 0
      ? <PilotMap key={scenario.scenario_id} scenarioCells={scenario.affected_cells} enableSidewalk={false} />
      : <p className="text-sm text-stone-700">This snapshot has no mapped repair cells.</p>}
  </div>;
}
