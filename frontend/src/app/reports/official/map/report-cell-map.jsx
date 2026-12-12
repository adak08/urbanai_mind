"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import CellCityProfile from "../../../cell-city-profile";
import { openChandigarhMap } from "../../../chandigarh-map";

const REPORT_COLORS = ["#d5a47b", "#ae652b", "#743712"];
const REVIEW_STATES = [
  ["Unverified", "unverified"],
  ["Needs information", "needs_information"],
  ["Verified", "verified"],
  ["Rejected", "rejected"],
];
const countLabel = (count) => count.toLocaleString("en-IN");

function reportFeatures(grid, cells) {
  const byCell = new Map(cells.map((cell) => [cell.h3_id, cell]));
  return {
      type: "FeatureCollection",
      features: grid.features.map((feature) => ({
        ...feature,
        properties: { ...feature.properties, total: byCell.get(feature.id)?.total ?? 0,
          priority: byCell.get(feature.id)?.peak_priority ?? null },
      })),
    };
}

function addReportLayers(map, grid) {
  map.addSource("report-grid", { type: "geojson", data: reportFeatures(grid, []) });
  map.addSource("report-outline", {
    type: "geojson",
    data: grid.boundary,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  });
  map.addLayer({
    id: "report-counts", type: "fill", source: "report-grid",
    filter: [">", ["get", "total"], 0],
    paint: { "fill-color": ["step", ["get", "total"], REPORT_COLORS[0], 2, REPORT_COLORS[1], 5, REPORT_COLORS[2]], "fill-opacity": 0.85 },
  });
  map.addLayer({
    id: "report-grid-lines", type: "line", source: "report-grid",
    paint: { "line-color": "#1e5945", "line-opacity": 0.38, "line-width": 1 },
  });
  map.addLayer({
    id: "report-boundary", type: "line", source: "report-outline",
    paint: { "line-color": "#134434", "line-width": 2 },
  });
  map.addLayer({
    id: "report-cell-selected", type: "line", source: "report-grid",
    filter: ["==", ["get", "h3_id"], ""],
    paint: { "line-color": "#0d1727", "line-width": 3.5 },
  });
  map.fitBounds(grid.bbox, { padding: 28, duration: 0, maxZoom: 14 });
}

function ReportMapCanvas({ cells, selected, setSelected, priority }) {
  const container = useRef(null);
  const loadedGrid = useRef(null);
  const [map, setMap] = useState(null);
  const [notice, setNotice] = useState("Loading Chandigarh report grid…");

  useEffect(() => {
    const controller = new AbortController();
    const target = container.current;
    let instance;
    async function start() {
      const response = await fetch("/api/pilot-grid?resolution=9", {
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
      });
      if (!response.ok) throw new Error("Detail grid unavailable.");
      const grid = await response.json();
      const opened = await openChandigarhMap(target, controller.signal);
      if (!opened) return;
      instance = opened.map;
      instance.on("error", ({ error }) => {
        if (error.message.includes("Worker failed")) setNotice("Map unavailable. Use the cell list to review counts.");
      });
      instance.once("load", () => {
        addReportLayers(instance, grid);
        loadedGrid.current = grid;
        instance.on("click", "report-counts", ({ features }) => {
          if (features?.[0]) setSelected(features[0].properties.h3_id);
        });
        instance.on("mouseenter", "report-counts", () => { instance.getCanvas().style.cursor = "pointer"; });
        instance.on("mouseleave", "report-counts", () => { instance.getCanvas().style.cursor = ""; });
        setMap(instance);
        setNotice(opened.hasBasemap ? "" : "Basemap unavailable. The pilot grid and report counts are displayed.");
      });
    }
    void start().catch(() => {
      if (!controller.signal.aborted) setNotice("Map unavailable. Use the cell list to review counts.");
    });
    return () => {
      controller.abort();
      instance?.remove();
    };
  }, [setSelected]);

  useEffect(() => {
    if (map && loadedGrid.current) map.getSource("report-grid")?.setData(reportFeatures(loadedGrid.current, cells));
  }, [map, cells]);

  useEffect(() => {
    map?.setFilter("report-cell-selected", ["==", ["get", "h3_id"], selected]);
  }, [map, selected]);
  useEffect(() => {
    if (!map) return;
    map.setFilter("report-counts", priority ? ["!=", ["get", "priority"], null] : [">", ["get", "total"], 0]);
    map.setPaintProperty("report-counts", "fill-color", priority
      ? ["interpolate", ["linear"], ["number", ["get", "priority"], 0], 0, "#e3e9f2", 100, "#203e69"]
      : ["step", ["get", "total"], REPORT_COLORS[0], 2, REPORT_COLORS[1], 5, REPORT_COLORS[2]]);
  }, [map, priority]);

  return <>
    <div
      ref={container} role="region" aria-label="Chandigarh report counts map"
      className="h-[min(66vh,600px)] min-h-85 overflow-hidden rounded-lg border border-stone-300 bg-[#eef3ee]"
    />
    {notice && <p className="mt-2 text-sm text-stone-700" role="status">{notice}</p>}
  </>;
}

export default function ReportCellMap({ counts, operational }) {
  const [priority, setPriority] = useState(false);
  const [selected, setSelected] = useState("");
  const cell = counts.cells.find((item) => item.h3_id === selected);
  return (
    <>
      <dl className="my-5 grid gap-2 sm:grid-cols-3">
        {[
          ["Mapped reports", counts.mapped_reports],
          ["Reports without a pin", counts.reports_without_pins],
          ["Reports outside the current grid", counts.reports_outside_current_grid],
        ].map(([label, value]) => (
          <div key={label} className="rounded-lg border border-stone-300 bg-white px-4 py-3">
            <dt className="text-sm text-stone-700">{label}</dt>
            <dd className="mt-1 text-xl font-semibold">{countLabel(value)}</dd>
          </div>
        ))}
      </dl>
      <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(15rem,1fr)]">
        <section className="min-w-0" aria-label="Report counts by location">
          <label className="text-sm"><input type="checkbox" checked={priority} onChange={(event) => setPriority(event.target.checked)} /> Show highest inspection priority per cell</label>
          <ReportMapCanvas cells={counts.cells} selected={selected} setSelected={setSelected} priority={priority} />
          {priority ? <p className="mt-3 text-sm">Darker blue indicates a higher reviewed score on the 0–100 scale. Unshaded cells have no available score.</p> : <ul aria-label="Reports per cell" className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-sm text-stone-800">
            {["1 report", "2–4 reports", "5 or more reports"].map((label, index) => (
              <li key={label} className="flex items-center gap-2">
                <span aria-hidden="true" className="h-3 w-3 rounded-sm" style={{ backgroundColor: REPORT_COLORS[index] }} />
                {label}
              </li>
            ))}
          </ul>}
        </section>
        <section aria-labelledby="cell-report-title" className="min-w-0 rounded-lg border border-stone-300 bg-white p-4">
          <h2 id="cell-report-title" className="text-lg font-semibold">Reports by cell</h2>
          {counts.cells.length === 0 ? <p className="mt-2 text-sm text-stone-700">No reports are mapped to the current Chandigarh grid.</p> : (
            <>
              <label className="mt-3 block text-sm font-medium">
                Select a cell with reports
                <select className="mt-1 w-full rounded-md border border-stone-400 px-2 py-2" value={selected} onChange={(event) => setSelected(event.target.value)}>
                  <option value="">Choose an H3 cell</option>
                  {counts.cells.map((item) => (
                    <option key={item.h3_id} value={item.h3_id}>{item.h3_id} · {countLabel(item.total)}</option>
                  ))}
                </select>
              </label>
              {cell && (
                <div aria-live="polite" className="mt-4">
                  <h3 className="font-semibold">{countLabel(cell.total)} {cell.total === 1 ? "report" : "reports"} in this cell</h3>
                  <p className="text-sm">Highest inspection priority · {cell.peak_priority == null ? "N/A" : `${cell.peak_priority}/100`}</p>
                  <Link prefetch={false} className="text-sm underline" href={`/copilot?cell=${cell.h3_id}`}>Investigate this cell in Copilot</Link>
                  <p><Link prefetch={false} className="text-sm underline" href={`/reports/official/priority?cell=${cell.h3_id}`}>View this cell’s inspection queue</Link></p>
                  <p className="mt-1 text-sm text-stone-700">
                    Unresolved canonical incidents · {operational
                      ? countLabel(operational.find((item) => item.h3_id === cell.h3_id)?.unresolved_incidents ?? 0)
                      : "N/A"}
                  </p>
                  <dl className="mt-2 space-y-1 text-sm text-stone-700">
                    {REVIEW_STATES.map(([label, field]) => (
                      <div key={field} className="flex items-center justify-between gap-2"><dt>{label}</dt><dd>{countLabel(cell[field])}</dd></div>
                    ))}
                  </dl>
                  <CellCityProfile cell={cell.h3_id} showMapLink />
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </>
  );
}
