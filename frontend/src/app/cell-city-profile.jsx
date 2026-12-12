"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

export const cityProfileCategories = {
  demographics: "Population and demographics", roads: "Mapped roads", footpaths: "Mapped footpaths",
  drainage: "Mapped drainage", water_quality: "Water quality records", projects: "Government projects",
};

export default function CellCityProfile({ cell, onDataset, showMapLink = false }) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!cell) return;
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]);
    fetch(`/api/city-profile?cell=${encodeURIComponent(cell)}`, { signal }).then(async (response) => {
      if (!response.ok) throw new Error("Cell profile unavailable");
      const data = await response.json();
      if (!controller.signal.aborted) setResult({ cell, data });
    }).catch(() => {
      if (!controller.signal.aborted) setResult({ cell, error: true });
    });
    return () => controller.abort();
  }, [cell]);
  if (!cell) return null;
  const current = result?.cell === cell ? result : null;
  const cellScope = `cell=${encodeURIComponent(cell)}`;
  return <section className="mt-4 space-y-2 border-t border-stone-200 pt-3 text-sm" aria-label="Reviewed city data for this cell">
    <h4 className="font-semibold">City data in this cell</h4>
    {!current && <p role="status">Loading reviewed sources…</p>}
    {current?.error && <p role="status">City data unavailable · N/A</p>}
    {current?.data && <dl className="space-y-2">
      {current.data.categories.map(({ category, records, status, sources }) => <div key={category}>
        <dt className="font-medium">{cityProfileCategories[category]}</dt>
        <dd>{status === "available" ? `${records} mapped` : status === "no_matches" ? "0 mapped in this inventory"
          : status === "citywide_only" ? "N/A · citywide records only" : "N/A · source unavailable"}
          {onDataset && status === "available" && <> · <button type="button" className="underline" onClick={() => onDataset(category)}>Show on map</button></>}
        </dd>
        {sources.map((source) => <dd key={source.source_key} className="text-xs text-stone-700">
          <a className="underline" href={source.source_url}>{source.publisher}</a> · {source.freshness}
          {source.retrieved_at && <> · retrieved <time dateTime={source.retrieved_at}>{source.retrieved_at.slice(0, 10)}</time></>}
        </dd>)}
      </div>)}
    </dl>}
    <Link prefetch={false} className="block underline" href={`/copilot?${cellScope}&profile=1`}>Investigate reviewed city data</Link>
    {showMapLink && <Link className="block underline" href={`/?${cellScope}#digital-twin`}>Open this cell in the digital twin</Link>}
  </section>;
}
