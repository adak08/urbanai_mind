export async function openChandigarhMap(container, signal, theme = document.documentElement.dataset.theme) {
  const maplibre = await import("maplibre-gl");
  const dark = theme !== "light";
  const basemap = await fetch(`https://tiles.openfreemap.org/styles/${dark ? "dark" : "positron"}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(2500)]),
  }).then((response) => response.ok ? response.json() : null).catch(() => null);
  if (signal.aborted) return null;
  if (basemap) {
    delete basemap.terrain;
    basemap.layers = (basemap.layers ?? []).filter((layer) => layer.type !== "fill-extrusion");
    if (dark) {
      // OpenFreeMap issue #135: keep woodland fills and place labels without the missing sprites.
      for (const layer of basemap.layers) {
        if (layer.paint?.["fill-pattern"] === "wood-pattern") delete layer.paint["fill-pattern"];
        const icon = layer.layout?.["icon-image"];
        if (icon?.[0] === "step" && icon[2] === "circle-11") delete layer.layout["icon-image"];
      }
    }
  }

  maplibre.setWorkerUrl("/maplibre-worker.mjs");
  const map = new maplibre.Map({
    container,
    style: basemap ?? {
      version: 8,
      sources: {},
      layers: [{ id: "background", type: "background", paint: { "background-color": dark ? "#19241f" : "#eef3ee" } }],
    },
    center: [76.778, 30.731],
    zoom: 11.5,
    maxPitch: 0,
    dragRotate: false,
    pitchWithRotate: false,
    touchPitch: false,
    attributionControl: { compact: false },
  });
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();
  map.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
  return { map, hasBasemap: Boolean(basemap) };
}
