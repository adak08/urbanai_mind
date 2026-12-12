"use client";

import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { useTheme } from "next-themes";
import { AnimatePresence, m } from "motion/react";
import { Crosshair, Layers3 } from "lucide-react";
import { openChandigarhMap } from "./chandigarh-map";
import { SidewalkDetails } from "./sidewalk-sample";
import CityProfileLayer from "./city-profile-layer";
import CellCityProfile from "./cell-city-profile";

const EMPTY = { type: "FeatureCollection", features: [] };
const NO_HIGHLIGHTS = [];

function addPilotLayers(map, theme) {
  const dark = theme !== "light";
  const edge = dark ? "#9fda94" : "#247658";
  const selected = dark ? "#d0fa88" : "#a66016";
  map.addSource("pilot-boundary", { type: "geojson", data: EMPTY });
  map.addSource("pilot-grid", { type: "geojson", data: EMPTY });
  map.addSource("sidewalk-sample", { type: "geojson", data: EMPTY });
  map.addSource("pilot-points", { type: "geojson", data: EMPTY });
  map.addSource("city-profile-layer", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "pilot-highlighted", type: "fill", source: "pilot-grid",
    filter: ["in", ["get", "h3_id"], ["literal", NO_HIGHLIGHTS]],
    paint: { "fill-color": "#9a4c08", "fill-opacity": 0.35 },
  });
  map.addLayer({
    id: "pilot-cells", type: "fill", source: "pilot-grid",
    paint: { "fill-color": "#187554", "fill-opacity": 0.16 },
  });
  map.addLayer({
    id: "pilot-cell-lines", type: "line", source: "pilot-grid",
    paint: { "line-color": edge, "line-opacity": dark ? 0.55 : 0.68, "line-width": 1 },
  });
  map.addSource("scenario-repairs", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "scenario-repair-fill", type: "fill", source: "scenario-repairs",
    paint: { "fill-color": "#6d28a4", "fill-opacity": 0.38 },
  });
  map.addLayer({
    id: "scenario-repair-outline", type: "line", source: "scenario-repairs",
    paint: { "line-color": "#6d28a4", "line-width": 3, "line-dasharray": [2, 1.5] },
  });
  map.addLayer({
    id: "pilot-border", type: "line", source: "pilot-boundary",
    paint: { "line-color": edge, "line-width": 2.2 },
  });
  map.addLayer({
    id: "pilot-selected-fill", type: "fill", source: "pilot-grid",
    filter: ["==", ["get", "h3_id"], ""],
    paint: { "fill-color": selected, "fill-opacity": .24 },
  });
  map.addLayer({
    id: "pilot-selected", type: "line", source: "pilot-grid",
    filter: ["==", ["get", "h3_id"], ""],
    paint: { "line-color": selected, "line-width": 3.5 },
  });
  map.addLayer({
    id: "sidewalk-markers", type: "circle", source: "sidewalk-sample",
    paint: { "circle-radius": 5, "circle-color": "#6d3a8d", "circle-stroke-color": "#fff", "circle-stroke-width": 1.4 },
  });
  map.addLayer({
    id: "sidewalk-selected", type: "circle", source: "sidewalk-sample",
    filter: ["==", ["get", "label_id"], 0],
    paint: { "circle-radius": 9, "circle-color": "#6d3a8d", "circle-stroke-color": "#fff", "circle-stroke-width": 2.4 },
  });
  map.addLayer({ id: "city-profile-areas", type: "fill", source: "city-profile-layer",
    filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#235886", "fill-opacity": 0.25 } });
  map.addLayer({ id: "city-profile-lines", type: "line", source: "city-profile-layer",
    filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": "#235886", "line-width": 2.5 } });
  map.addLayer({ id: "city-profile-points", type: "circle", source: "city-profile-layer",
    filter: ["==", ["geometry-type"], "Point"], paint: { "circle-color": "#235886", "circle-radius": 4 } });
  map.addLayer({ id: "pilot-point-markers", type: "circle", source: "pilot-points",
    paint: { "circle-radius": 4, "circle-color": "#175785", "circle-stroke-color": "#fff", "circle-stroke-width": 1 } });
}

function extendBounds(bounds, coordinates) {
  if (typeof coordinates[0] === "number") {
    const [longitude, latitude] = coordinates;
    if (!Number.isFinite(longitude) || !Number.isFinite(latitude)) return;
    bounds[0] = Math.min(bounds[0], longitude);
    bounds[1] = Math.min(bounds[1], latitude);
    bounds[2] = Math.max(bounds[2], longitude);
    bounds[3] = Math.max(bounds[3], latitude);
    return;
  }
  for (const part of coordinates) extendBounds(bounds, part);
}

function MapCanvas({ theme, opacity, grid, selected, highlights, fitCells, selectCell, sidewalk, selectedLabel, selectLabel, sampleFocus, scenarioFeatures, facilities, selectFacility, profileFeatures, selectProfileFeature }) {
  const container = useRef(null);
  const fitted = useRef(false);
  const focusedSample = useRef(0);
  const [map, setMap] = useState(null);
  const [notice, setNotice] = useState("");
  const chooseCell = useEffectEvent(selectCell);
  const chooseLabel = useEffectEvent(selectLabel);
  const chooseFacility = useEffectEvent(selectFacility);
  const chooseProfile = useEffectEvent(selectProfileFeature);

  useEffect(() => {
    const target = container.current;
    if (!target) return;

    const controller = new AbortController();
    let instance;
    fitted.current = false;

    async function start() {
      const opened = await openChandigarhMap(target, controller.signal, theme);
      if (!opened) return;
      const { map: view, hasBasemap } = opened;
      instance = view;
      if (!hasBasemap) setNotice("Basemap unavailable. The pilot outline and grid are still available.");
      view.on("error", ({ error }) => {
        if (error.message.includes("Worker failed")) {
          setNotice("The map could not start. You can still inspect cells using the list.");
          return;
        }
        if (hasBasemap && view.getStyle()?.layers) {
          setNotice("Some basemap details could not load.");
        }
      });
      view.once("load", () => {
        addPilotLayers(view, theme);
        view.on("click", (event) => {
          const [facility] = view.queryRenderedFeatures(event.point, { layers: ["pilot-point-markers"] });
          if (facility) {
            chooseFacility(facility.properties);
            return;
          }
          const [label] = view.queryRenderedFeatures(event.point, { layers: ["sidewalk-selected", "sidewalk-markers"] });
          if (label) {
            chooseLabel(String(label.properties.label_id));
            return;
          }
          const [profileFeature] = view.queryRenderedFeatures(event.point, { layers: ["city-profile-points", "city-profile-lines", "city-profile-areas"] });
          const [cell] = view.queryRenderedFeatures(event.point, { layers: ["pilot-cells"] });
          if (cell) chooseCell(cell.properties.h3_id);
          chooseProfile(profileFeature?.properties ?? null);
        });
        view.on("mouseenter", "pilot-cells", () => { view.getCanvas().style.cursor = "pointer"; });
        view.on("mouseleave", "pilot-cells", () => { view.getCanvas().style.cursor = ""; });
        setMap(view);
      });
    }

    void start().catch(() => {
      if (!controller.signal.aborted) {
        setNotice("The map could not start. You can still inspect cells using the list.");
      }
    });
    return () => {
      controller.abort();
      instance?.remove();
    };
  }, [theme]);

  useEffect(() => {
    if (!map || !container.current) return;
    const observer = new ResizeObserver(() => map.resize());
    observer.observe(container.current);
    return () => observer.disconnect();
  }, [map]);

  useEffect(() => {
    if (!map) return;
    if (grid) {
      const boundarySource = map.getSource("pilot-boundary");
      boundarySource?.setData(grid.boundary);
      if (!fitted.current) {
        map.fitBounds(grid.bbox, { padding: 34, duration: 0, maxZoom: 14 });
        fitted.current = true;
      }
    }
    map.getSource("pilot-grid")?.setData(
      grid ? { type: "FeatureCollection", features: grid.features } : EMPTY,
    );
  }, [grid, map]);

  useEffect(() => {
    map?.setFilter("pilot-selected", ["==", ["get", "h3_id"], selected]);
    map?.setFilter("pilot-selected-fill", ["==", ["get", "h3_id"], selected]);
  }, [map, selected]);

  useEffect(() => {
    map?.setPaintProperty("pilot-cells", "fill-opacity", opacity / 100);
  }, [map, opacity]);

  useEffect(() => {
    map?.getSource("pilot-points")?.setData(facilities ?? EMPTY);
  }, [map, facilities]);

  useEffect(() => {
    map?.getSource("city-profile-layer")?.setData(profileFeatures ? { type: "FeatureCollection", features: profileFeatures } : EMPTY);
  }, [map, profileFeatures]);

  useEffect(() => {
    map?.getSource("scenario-repairs")?.setData(
      scenarioFeatures ? { type: "FeatureCollection", features: scenarioFeatures } : EMPTY,
    );
  }, [map, scenarioFeatures]);

  useEffect(() => {
    const ids = grid?.features.filter(({ id }) => highlights.includes(id)).map(({ id }) => id) ?? NO_HIGHLIGHTS;
    map?.setFilter("pilot-highlighted", ["in", ["get", "h3_id"], ["literal", ids]]);
  }, [grid, highlights, map]);

  useEffect(() => {
    if (!map || !grid || !fitCells?.length) return;
    const features = grid.features.filter(({ id }) => fitCells.includes(id));
    if (features.length !== new Set(fitCells).size) return;
    const bounds = [Infinity, Infinity, -Infinity, -Infinity];
    for (const feature of features) extendBounds(bounds, feature.geometry.coordinates);
    if (bounds.every(Number.isFinite) && bounds[0] >= grid.bbox[0] - 1e-8 && bounds[1] >= grid.bbox[1] - 1e-8 &&
        bounds[2] <= grid.bbox[2] + 1e-8 && bounds[3] <= grid.bbox[3] + 1e-8) {
      map.fitBounds(bounds, { duration: 650, padding: 40, maxZoom: 16 });
    }
  }, [fitCells, grid, map]);

  useEffect(() => {
    map?.getSource("sidewalk-sample")?.setData(
      sidewalk ? { type: "FeatureCollection", features: sidewalk.features } : EMPTY,
    );
  }, [map, sidewalk]);

  useEffect(() => {
    map?.setFilter("sidewalk-selected", ["==", ["get", "label_id"], Number(selectedLabel)]);
  }, [map, selectedLabel]);

  useEffect(() => {
    if (map && sidewalk && sampleFocus > focusedSample.current) {
      map.fitBounds(sidewalk.bbox, { duration: 650, padding: 45, maxZoom: 17 });
      focusedSample.current = sampleFocus;
    }
  }, [map, sidewalk, sampleFocus]);

  return (
    <div className="relative isolate overflow-hidden rounded-xl border border-stone-300 bg-[#eef3ee]">
      <div ref={container} role="region" aria-label="Chandigarh pilot map" className="h-[min(65vh,620px)] min-h-85" />
      {notice && <p role="status" className="absolute left-3 top-3 max-w-[75%] rounded-md bg-white px-3 py-2 text-sm text-stone-800 shadow">{notice}</p>}
    </div>
  );
}

export default function PilotMap({ selection, onSelection, enableSidewalk = true, scenarioCells = null, enableProfile = false, initialCell = "" }) {
  const { resolvedTheme } = useTheme();
  const theme = resolvedTheme === "light" ? "light" : "dark";
  const [opacity, setOpacity] = useState(16);
  const [focusCells, setFocusCells] = useState(initialCell ? [initialCell] : null);
  const [profileCategory, setProfileCategory] = useState("");
  const [profileUsesCell, setProfileUsesCell] = useState(false);
  const [profileFeatures, setProfileFeatures] = useState(null);
  const [profileFeature, setProfileFeature] = useState(null);
  const [ownPointLayer, setOwnPointLayer] = useState("");
  const [inventory, setInventory] = useState(null);
  const [facility, setFacility] = useState(null);
  const layerPaths = { critical_facilities: "facilities", station_observations: "station-map", pm25_forecast: "forecast-map" };
  const pointLayer = !scenarioCells && (selection ? selection.layer : ownPointLayer);
  const pointPath = Object.hasOwn(layerPaths, pointLayer) ? layerPaths[pointLayer] : null;
  const points = inventory?.path === pointPath ? inventory.data : null;
  useEffect(() => {
    if (!pointPath) return;
    const controller = new AbortController();
    fetch(`/api/${pointPath}`, { signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error();
      let data = await response.json();
      if (pointPath === "forecast-map") {
        const { model_grid: grid } = data;
        if (!Number.isFinite(grid?.longitude) || !Number.isFinite(grid?.latitude)) throw new Error();
        data = { type: "FeatureCollection", features: [{ type: "Feature", id: "cams",
          geometry: { type: "Point", coordinates: [grid.longitude, grid.latitude] },
          properties: { name: data.source, category: "Six-hour forecast", value: data.concentration_ug_m3,
            valid_at: data.target_at, source_url: data.source_url } }] };
      }
      if (!controller.signal.aborted) setInventory({ path: pointPath, data });
    }).catch(() => { if (!controller.signal.aborted) setInventory({ path: pointPath, data: { error: true } }); });
    return () => controller.abort();
  }, [pointPath]);
  const [ownResolution, setResolution] = useState(initialCell.startsWith("89") ? 9 : 8);
  const [request, setRequest] = useState(null);
  const [retry, setRetry] = useState(0);
  const [ownSelected, setSelected] = useState(initialCell);
  const [showSidewalk, setShowSidewalk] = useState(true);
  const [sidewalkRequest, setSidewalkRequest] = useState(null);
  const [sampleRetry, setSampleRetry] = useState(0);
  const [sampleFocus, setSampleFocus] = useState(0);
  const [selectedLabel, setSelectedLabel] = useState("");
  const resolution = scenarioCells ? 9 : selection?.resolution ?? ownResolution;
  const selected = selection?.cellId ?? ownSelected;
  const highlights = selection?.highlights ?? NO_HIGHLIGHTS;
  const filter = selection?.filter ?? "all";
  const sidewalkEnabled = enableSidewalk || selection?.layer === "sidewalk_sample";
  const current = request?.resolution === resolution ? request : null;
  const grid = current && "grid" in current ? current.grid : null;
  const visibleGrid = useMemo(() => {
    if (!grid || filter === "all") return grid;
    return { ...grid, features: grid.features.filter(({ properties }) => properties.is_partial === (filter === "partial")) };
  }, [filter, grid]);
  const scenarioFeatures = useMemo(() => {
    if (!grid || !scenarioCells) return null;
    const affected = new Set(scenarioCells);
    return grid.features.filter(({ id }) => affected.has(id));
  }, [grid, scenarioCells]);
  const scenarioFit = useMemo(() => scenarioFeatures?.map(({ id }) => id), [scenarioFeatures]);
  const error = current && "error" in current ? current.error : null;
  const cell = visibleGrid?.features.find((feature) => feature.id === selected)?.properties;
  const selectCell = useCallback((cellId) => {
    setProfileFeature(null);
    setFocusCells(null);
    if (onSelection) onSelection({ ...selection, resolution, cellId, highlights: NO_HIGHLIGHTS, fitCells: null });
    else setSelected(cellId);
  }, [onSelection, resolution, selection]);
  const sidewalk = sidewalkRequest && "sample" in sidewalkRequest ? sidewalkRequest.sample : null;
  const sidewalkError = sidewalkRequest && "error" in sidewalkRequest ? sidewalkRequest.error : null;

  useEffect(() => {
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]);
    void fetch(`/api/pilot-grid?resolution=${resolution}`, { signal })
      .then(async (response) => {
        if (controller.signal.aborted) return;
        if (!response.ok) {
          const { detail } = await response.json();
          throw new Error(typeof detail === "string" ? detail : "Pilot grid unavailable.");
        }
        const grid = await response.json();
        if (!controller.signal.aborted) setRequest({ resolution, grid });
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          const message = error instanceof Error && error.name === "Error" ? error.message : "Pilot grid unavailable.";
          setRequest({ resolution, error: message });
        }
      });
    return () => controller.abort();
  }, [resolution, retry]);

  useEffect(() => {
    if (!sidewalkEnabled) return;
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]);
    void fetch("/api/sidewalk-sample", { signal })
      .then(async (response) => {
        const payload = await response.json();
        if (controller.signal.aborted) return;
        if (response.ok) setSidewalkRequest({ sample: payload });
        else setSidewalkRequest({ error: payload.detail ?? "Historical sidewalk sample unavailable." });
      })
      .catch(() => {
        if (!controller.signal.aborted) setSidewalkRequest({ error: "Historical sidewalk sample unavailable." });
      });
    return () => controller.abort();
  }, [sidewalkEnabled, sampleRetry]);

  function changeResolution(next) {
    if (next === resolution) return;
    setProfileFeature(null);
    setFocusCells(null);
    if (onSelection) onSelection({ ...selection, resolution: next, cellId: "", highlights: NO_HIGHLIGHTS, fitCells: null });
    else {
      setSelected("");
      setResolution(next);
    }
    setRequest(null);
  }

  return (
    <section aria-labelledby="map-title" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 id="map-title" className="flex items-center gap-2 text-2xl font-semibold tracking-tight sm:text-3xl">
            <Layers3 size={21} className="text-primary" />{scenarioCells ? "Hypothetical repair map" : "Chandigarh pilot map"}</h2>
          <p className="mt-2 text-sm text-stone-600">Approximate OpenStreetMap boundary for Chandigarh UT.</p>
        </div>
        {!scenarioCells && <div role="group" aria-label="H3 resolution" className="flex gap-1 rounded-lg border border-stone-300 bg-white p-1">
          {[8, 9].map((level) => (
            <button key={level} type="button" aria-pressed={resolution === level}
              onClick={() => changeResolution(level)}
              className="rounded-md px-3 py-2 text-sm font-medium text-stone-700 aria-pressed:bg-emerald-950 aria-pressed:text-white">
              {level === 8 ? "Overview" : "Detail"} · {level}
            </button>
          ))}
        </div>}
      </div>
      {scenarioCells && <p className="text-sm text-stone-700" role="status">
        <span aria-hidden="true" className="mr-2 inline-block size-3 border-2 border-dashed border-purple-700 bg-purple-200" />
        Purple cells contain selected hypothetical repairs. Shading shows location only.
        {scenarioFeatures && ` ${scenarioFeatures.length} of ${new Set(scenarioCells).size} snapshot cells on the current grid.`}
      </p>}
      {!scenarioCells && <div className="urban-map-controls text-sm">
        <div className="mb-2">
          <label className="inline-flex items-center gap-2 text-xs text-stone-700">H3 fill opacity
            <input type="range" min="4" max="70" value={opacity} onChange={(event) => setOpacity(Number(event.target.value))} />
            <span aria-hidden="true">{opacity}%</span>
          </label>
        </div>
        <label>Map overlay <select value={pointPath ? pointLayer : ""} onChange={(event) => {
          const layer = event.target.value;
          setOwnPointLayer(layer);
          setFacility(null);
          if (onSelection) onSelection({ ...selection, layer: layer || "pilot_grid" });
        }}>
          <option value="">None</option><option value="critical_facilities">Schools and healthcare facilities</option>
          <option value="station_observations">PM2.5 stations and active warnings</option>
          <option value="pm25_forecast">Six-hour CAMS forecast</option>
        </select></label>
        {pointPath && <p className="urban-map-status" role="status">{points?.features ? (pointPath === "facilities"
          ? `${points.features.length} facilities. OpenStreetMap snapshot ${points.source_at.slice(0, 10)}. Coverage varies.`
          : pointPath === "station-map" ? "Latest stored measurement at each station. Check the observation time."
          : "Coarse CAMS model grid point. Provider issue time and uncertainty are unavailable.")
          : points?.error ? "Map overlay unavailable." : "Loading map overlay..."}</p>}
        {(pointPath === "facilities" ? (facility?.path === pointPath ? [facility.details] : []) :
          points?.features?.map((feature) => feature.properties) ?? []).map((item) =>
          <p className="urban-map-status" key={item.name + item.category}>{item.name || "Unnamed facility"} · {item.category}
            {Number.isFinite(item.value) && ` · ${item.value} µg/m³ · ${item.valid_at}`}
            {item.freshness && ` · ${item.freshness}`}
            {item.source_url?.startsWith("https://") && <> · <a className="underline" href={item.source_url}>Source</a></>}
            {item.alert_id && <> · <a className="underline" href={`/copilot?alert=${encodeURIComponent(item.alert_id)}`}>Investigate warning</a></>}
          </p>)}
      </div>}
      {enableProfile && <CityProfileLayer selected={cell?.h3_id} category={selection?.profileLayer ?? profileCategory} setCategory={(category) => {
        setProfileCategory(category);
        if (selection?.profileLayer) onSelection({ ...selection, profileLayer: null });
      }}
        useCell={selection?.profileLayer ? Boolean(cell) : profileUsesCell} setUseCell={(useCell) => {
          setProfileUsesCell(useCell);
          if (selection?.profileLayer) {
            setProfileCategory(selection.profileLayer);
            onSelection({ ...selection, profileLayer: null });
          }
        }} onLayer={setProfileFeatures}
        feature={profileFeature} onFeature={setProfileFeature} />}
      {enableSidewalk && <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        <label className="flex items-center gap-2 font-medium">
          <input type="checkbox" className="accent-purple-800" checked={showSidewalk}
            onChange={(event) => { setShowSidewalk(event.target.checked); setSelectedLabel(""); }} />
          Show historical sidewalk labels
        </label>
        <button type="button" disabled={!showSidewalk || !sidewalk} onClick={() => setSampleFocus((value) => value + 1)}
          className="rounded border border-stone-300 bg-white px-3 py-1.5 disabled:opacity-50">
          Zoom to sidewalk sample
        </button>
      </div>}
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <MapCanvas key={theme} theme={theme} opacity={opacity} grid={visibleGrid}
          selected={cell?.h3_id ?? ""} highlights={highlights} fitCells={scenarioFit ?? focusCells ?? selection?.fitCells}
          facilities={points?.features ? points : null} selectFacility={(details) => setFacility({ path: pointPath, details })}
          selectCell={selectCell} sidewalk={sidewalkEnabled && showSidewalk ? sidewalk : null}
          selectedLabel={selectedLabel} selectLabel={setSelectedLabel} sampleFocus={sampleFocus} scenarioFeatures={scenarioFeatures}
          profileFeatures={profileFeatures} selectProfileFeature={setProfileFeature} />
        <aside aria-label="Map details" className="space-y-4">
          {sidewalkEnabled && showSidewalk && <SidewalkDetails sample={sidewalk} selectedId={selectedLabel} selectLabel={setSelectedLabel}
            error={sidewalkError} retry={() => { setSidewalkRequest(null); setSampleRetry((value) => value + 1); }} />}
          <section aria-label="H3 cell details" className="rounded-xl border border-stone-300 bg-white px-5 py-5">
          <h3 className="font-semibold">H3 cells</h3>
          <div className="mt-2 text-sm text-stone-700" role={error ? "alert" : "status"}>
            {error ?? (grid ? `${grid.features.length.toLocaleString("en-IN")} cells at resolution ${resolution}` : "Loading pilot grid…")}
          </div>
          {error && <button type="button" className="mt-3 rounded border border-stone-300 px-3 py-1.5 text-sm" onClick={() => { setRequest(null); setRetry((value) => value + 1); }}>Retry grid</button>}
          <label htmlFor="pilot-cell-select" className="mt-5 block text-sm font-medium">Select a cell</label>
          <select id="pilot-cell-select" value={cell?.h3_id ?? ""} onChange={(event) => selectCell(event.target.value)} disabled={!grid}
            className="mt-2 w-full rounded-md border border-stone-300 bg-white px-2 py-2 font-mono text-sm disabled:opacity-60">
            <option value="">Choose an H3 cell</option>
            {visibleGrid?.features.map(({ properties }) => <option key={properties.h3_id} value={properties.h3_id}>{properties.h3_id}</option>)}
          </select>
          <div aria-live="polite" className="mt-4 min-h-22 text-sm text-stone-700">
            {cell ? <dl className="space-y-2">
              <div><dt className="text-xs text-stone-600">H3 ID</dt><dd className="font-mono font-medium">{cell.h3_id}</dd></div>
              <div><dt className="text-xs text-stone-600">Coverage</dt><dd>{cell.is_partial ? "Clipped at the pilot boundary" : "Entire cell within the pilot boundary"}</dd></div>
              {scenarioCells && <div><dt className="text-xs text-stone-600">Hypothetical repair</dt><dd>{scenarioCells.includes(cell.h3_id) ? "Selected in this snapshot" : "Outside this snapshot’s selection"}</dd></div>}
            </dl> : <p>Choose a cell on the map or from the list.</p>}
          </div>
          {cell && <button className="ui-button ui-button-secondary mt-2" type="button" onClick={() => setFocusCells([cell.h3_id])}><Crosshair size={15} /> Focus cell</button>}
          <AnimatePresence initial={false}>{enableProfile && cell && <m.div key={cell.h3_id}
            initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0 }} transition={{ duration: .18 }}>
            <CellCityProfile cell={cell.h3_id} onDataset={(category) => {
              setProfileCategory(category);
              setProfileUsesCell(true);
              setProfileFeature(null);
              if (selection?.profileLayer) onSelection({ ...selection, profileLayer: null });
            }} />
          </m.div>}</AnimatePresence>
          <div className="mt-4 border-t border-stone-200 pt-4 text-xs leading-relaxed text-stone-600">
            <p>Boundary data © <a className="underline" href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> · <a className="underline" href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a></p>
            {grid && <p className="mt-1"><a className="underline" href="https://www.openstreetmap.org/relation/1942809">Relation 1942809</a>, revision {grid.provenance.osm_relation_version}. Snapshot {grid.provenance.snapshot_retrieved_date}.</p>}
          </div>
          </section>
        </aside>
      </div>
    </section>
  );
}
