"use client";

import { useEffect, useRef, useState } from "react";
import { openChandigarhMap } from "../chandigarh-map";

const EMPTY_PIN = { type: "FeatureCollection", features: [] };

export default function PinMap({ latitude, longitude, choosePin }) {
  const container = useRef(null);
  const [map, setMap] = useState(null);
  const [notice, setNotice] = useState("Loading Chandigarh map…");

  useEffect(() => {
    const target = container.current;
    const controller = new AbortController();
    let instance;

    async function start() {
      const response = await fetch("/api/pilot-grid?resolution=8", {
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
      });
      if (!response.ok) throw new Error("Pilot boundary unavailable.");
      const { boundary, bbox } = await response.json();
      const opened = await openChandigarhMap(target, controller.signal);
      if (!opened) return;
      instance = opened.map;
      instance.on("error", ({ error }) => {
        if (error.message.includes("Worker failed")) setNotice("Map unavailable. Enter coordinates below.");
      });
      instance.once("load", () => {
        instance.addSource("report-boundary", {
          type: "geojson", data: boundary, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
        });
        instance.addLayer({
          id: "report-boundary-fill", type: "fill", source: "report-boundary",
          paint: { "fill-color": "#187554", "fill-opacity": 0.13 },
        });
        instance.addLayer({
          id: "report-boundary-line", type: "line", source: "report-boundary",
          paint: { "line-color": "#0b4837", "line-width": 2 },
        });
        instance.addSource("report-pin", { type: "geojson", data: EMPTY_PIN });
        instance.addLayer({
          id: "report-pin-marker", type: "circle", source: "report-pin",
          paint: { "circle-radius": 8, "circle-color": "#9a4c08", "circle-stroke-color": "#fff", "circle-stroke-width": 2 },
        });
        instance.fitBounds(bbox, { padding: 25, duration: 0, maxZoom: 14 });
        instance.getCanvas().style.cursor = "crosshair";
        instance.on("click", ({ lngLat }) => choosePin(lngLat.lat.toFixed(6), lngLat.wrap().lng.toFixed(6)));
        setMap(instance);
        setNotice(opened.hasBasemap ? "" : "Basemap unavailable. The approximate Chandigarh outline is displayed.");
      });
    }

    void start().catch(() => {
      if (!controller.signal.aborted) setNotice("Map unavailable. Enter coordinates below.");
    });
    return () => {
      controller.abort();
      instance?.remove();
    };
  }, [choosePin]);

  useEffect(() => {
    const lat = Number(latitude);
    const lon = Number(longitude);
    const valid = latitude && longitude && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
    map?.getSource("report-pin")?.setData(valid ? {
      type: "Feature",
      geometry: { type: "Point", coordinates: [lon, lat] },
      properties: {},
    } : EMPTY_PIN);
  }, [map, latitude, longitude]);

  return (
    <div>
      <div ref={container} role="region" aria-label="Chandigarh report pin map" className="h-64 overflow-hidden rounded-md border border-stone-300 bg-[#eef3ee]" />
      {notice && <p className="mt-2 text-sm text-stone-700" role="status">{notice}</p>}
    </div>
  );
}
