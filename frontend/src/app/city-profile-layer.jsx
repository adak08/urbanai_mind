"use client";

import { useEffect, useState } from "react";
import { cityProfileCategories as categories } from "./cell-city-profile";

export default function CityProfileLayer({ selected, category, setCategory, useCell, setUseCell, onLayer, feature, onFeature }) {
  const [result, setResult] = useState(null);
  const cell = useCell ? selected : "";
  const requestKey = `${category}:${cell}`;
  const current = result?.key === requestKey ? result : null;
  useEffect(() => {
    if (!category) return;
    const controller = new AbortController();
    const parameters = new URLSearchParams({ category, ...(cell ? { cell } : {}) });
    async function load() {
      try {
        const [plain, filtered] = await Promise.all([
          fetch("/api/city-profile", { signal: controller.signal }),
          fetch(`/api/city-profile?${parameters}`, { signal: controller.signal }),
        ]);
        if (!plain.ok || !filtered.ok) throw new Error();
        const [inventory, profile] = await Promise.all([plain.json(), filtered.json()]);
        if (!controller.signal.aborted) setResult({ key: requestKey, inventory, profile });
      } catch {
        if (!controller.signal.aborted) setResult({ key: requestKey, error: true });
      }
    }
    void load();
    return () => controller.abort();
  }, [category, cell, requestKey]);
  useEffect(() => {
    onLayer(current?.profile?.records?.filter((row) => row.geometry).map((row) => ({
      type: "Feature", geometry: row.geometry, properties: { label: row.label, locator: row.locator, url: row.source_url },
    })) ?? null);
  }, [current, onLayer]);
  return <section id="city-profile" aria-labelledby="profile-heading" className="space-y-2 text-sm">
    <h3 id="profile-heading" className="sr-only">City profile</h3>
    <label className="font-medium">Dataset <select value={category} onChange={(event) => { setCategory(event.target.value); onFeature(null); }}>
      <option value="">Choose a dataset</option>
      {Object.entries(categories).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>
    {category && <>
      <label className="ml-4"><input type="checkbox" checked={Boolean(useCell && selected)} disabled={!selected}
        onChange={(event) => { setUseCell(event.target.checked); onFeature(null); }} /> Use selected H3 cell</label>
      <p role="status">{current?.error ? "City profile is unavailable. Value: N/A." : !current ? "Loading reviewed records…"
        : current.profile.status === "missing" ? "No published records in this scope. Value: N/A."
          : `${current.profile.records.length} records${current.profile.limited ? " shown within the display limit" : ""}${cell ? ` in H3 ${cell}` : ""}.`}</p>
      {current?.inventory?.sources.filter((source) => source.category === category).map((source) => <p className="text-stone-700" key={source.source_key}>
        <a className="font-semibold underline" href={source.source_url}>{source.publisher}</a> · {source.coverage} · {source.freshness}
        {source.retrieved_at && ` · Snapshot retrieved ${source.retrieved_at.slice(0, 10)}`}
      </p>)}
      {feature && <p role="status"><strong>{feature.label}</strong>{feature.locator && <> · <a className="underline" href={feature.url}>{feature.locator}</a></>}</p>}
      {current?.profile?.records?.some((row) => row.metric) && <ul className="max-h-64 space-y-2 overflow-auto rounded border border-stone-300 p-3">
        {current.profile.records.filter((row) => row.metric).map((row) => <li key={`${row.source_key}:${row.external_id}`}>
          <strong>{row.label}</strong> · {row.metric} {row.value ?? "N/A"} {row.value != null && row.unit}
          {row.status && ` · ${row.status}`}{row.observed_on && ` · ${row.observed_on}`}
          {row.locator && <> · <a className="underline" href={row.source_url}>{row.locator}</a></>}
        </li>)}
      </ul>}
    </>}
  </section>;
}
