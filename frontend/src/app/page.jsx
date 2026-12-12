import { Suspense } from "react";
import CurrentPM25 from "./current-pm25";
import CurrentWeather from "./current-weather";
import OverviewMap from "./overview-map";
import PM25Sample from "./pm25-sample";
import PM25Forecast from "./pm25-forecast";
import WeatherSample from "./weather-sample";
import LandingHero from "./landing-hero";
import { previewCells } from "./hero-geometry";
import CityMetrics from "./city-metrics";

export const dynamic = "force-dynamic";

async function readPilot(path) {
  const apiBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

  try {
    const response = await fetch(new URL(path, apiBaseUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });

    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

function PanelSkeleton() {
  return <div className="urban-skeleton" role="status" aria-label="Loading city evidence"><span /><span /></div>;
}

export default async function Home({ searchParams }) {
  const [{ cell }, grid, profile, warnings] = await Promise.all([
    searchParams, readPilot("/api/cities/IN-CH/cells?resolution=8"), readPilot("/api/cities/IN-CH/profile"),
    readPilot("/api/cities/IN-CH/early-warnings"),
  ]);
  const initialCell = typeof cell === "string" && /^8[89][0-9a-f]{13}$/.test(cell) ? cell : "";
  const sources = {};
  const values = { cells: grid?.features?.length ?? null, warnings: warnings?.alerts?.length ?? null, roads: null, footpaths: null };
  for (const category of ["roads", "footpaths"]) {
    const items = profile?.sources?.filter((source) => source.category === category) ?? [];
    // The headline refers specifically to the published OSM network snapshot.
    const source = items.find((item) => item.source_key === `osm-${category}`);
    if (source) {
      values[category] = source.records;
      sources[category] = source;
    }
  }

  return (
    <main className="urban-overview">
      <LandingHero cells={previewCells(grid)} snapshot={grid?.provenance?.snapshot_retrieved_date} />
      <CityMetrics values={values} sources={sources} />
      <OverviewMap key={initialCell} initialCell={initialCell} />
      <section aria-labelledby="observations-heading" className="urban-observations">
        <h2 id="observations-heading">Weather and air quality</h2>
        <div className="urban-observation-grid">
          <Suspense fallback={<PanelSkeleton />}><CurrentWeather /></Suspense>
          <Suspense fallback={<PanelSkeleton />}><CurrentPM25 /></Suspense>
          <Suspense fallback={<PanelSkeleton />}><PM25Forecast /></Suspense>
        </div>
        <Suspense fallback={<PanelSkeleton />}><WeatherSample /></Suspense>
        <Suspense fallback={<PanelSkeleton />}><PM25Sample /></Suspense>
      </section>
    </main>
  );
}
