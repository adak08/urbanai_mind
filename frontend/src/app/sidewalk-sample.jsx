const LABEL_TYPES = {
  CurbRamp: "Curb ramp",
  NoCurbRamp: "Missing curb ramp",
  Crosswalk: "Crosswalk",
  SurfaceProblem: "Surface problem",
  Obstacle: "Obstacle",
  Signal: "Pedestrian signal",
  NoSidewalk: "Missing sidewalk",
  Other: "Other",
};

function sourceReview(label) {
  if (label.source_correct === true) return "Source validated as correct";
  if (label.source_correct === false) return "Source marked incorrect";
  return label.agree_count + label.disagree_count + label.unsure_count
    ? "Source reviews inconclusive" : "No source reviews";
}

export function SidewalkDetails({ sample, selectedId, selectLabel, error, retry }) {
  const feature = sample?.features.find((item) => item.id === selectedId);
  const label = feature?.properties;
  return (
    <section aria-labelledby="sidewalk-title" className="rounded-xl border border-stone-300 bg-white p-5 text-sm">
      <h3 id="sidewalk-title" className="font-semibold">Historical sidewalk labels</h3>
      <p className="mt-2 text-stone-700" role={error ? "alert" : "status"}>
        {error ?? (sample ? `${sample.features.length} source labels in ${sample.provenance.region_name}` : "Loading historical sidewalk sample…")}
      </p>
      {error && <button type="button" className="mt-2 rounded border border-stone-300 px-3 py-1.5" onClick={retry}>Retry sidewalk sample</button>}
      {sample && <>
        <p className="mt-2 text-xs leading-relaxed text-stone-600">
          Purple points include disputed labels. They describe historical imagery. Current conditions are unknown.
        </p>
        <label htmlFor="sidewalk-label-select" className="mt-4 block font-medium">Select a sidewalk label</label>
        <select id="sidewalk-label-select" value={selectedId} onChange={(event) => selectLabel(event.target.value)}
          className="mt-2 w-full rounded-md border border-stone-300 bg-white px-2 py-2">
          <option value="">Choose a label</option>
          {sample.features.map(({ properties }) => (
            <option key={properties.label_id} value={properties.label_id}>
              {LABEL_TYPES[properties.label_type]} · {properties.label_id}
            </option>
          ))}
        </select>
        {label && feature && <dl aria-live="polite" className="mt-3 space-y-2 text-stone-700">
          <div><dt className="text-xs text-stone-600">Label {label.label_id}</dt><dd className="font-medium">{LABEL_TYPES[label.label_type]}</dd></div>
          <div><dt className="text-xs text-stone-600">Label created (UTC)</dt><dd>{new Date(label.label_created_at).toISOString().replace("T", " ").replace(/\.\d+Z$/, "")}</dd></div>
          <div><dt className="text-xs text-stone-600">Imagery month reported by source</dt><dd>{label.image_capture_month ?? "N/A"}{label.imagery_provider === "gsv" ? " · Google Street View" : ""}</dd></div>
          <div><dt className="text-xs text-stone-600">Project Sidewalk review</dt><dd>{sourceReview(label)} · {label.agree_count} agree, {label.disagree_count} disagree, {label.unsure_count} unsure</dd></div>
          <div><dt className="text-xs text-stone-600">Longitude, latitude</dt><dd className="font-mono">{feature.geometry.coordinates.map((coordinate) => coordinate.toFixed(6)).join(", ")}</dd></div>
        </dl>}
        <p className="mt-3 border-t border-stone-200 pt-3 text-xs text-stone-600">
          <a className="underline" href="https://sidewalk-chandigarh.cs.washington.edu/api">Project Sidewalk</a> · CC0 1.0 · Snapshot {sample.provenance.retrieved_at.slice(0, 10)}
        </p>
      </>}
    </section>
  );
}
