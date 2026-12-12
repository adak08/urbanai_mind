import EvidenceChart from "./evidence-chart";

async function getWeatherSample() {
  const apiBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  try {
    const response = await fetch(new URL("/api/cities/IN-CH/weather-sample", apiBaseUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (response.status === 404) return { message: "No Chandigarh weather sample is loaded." };
    if (response.ok) return { sample: await response.json() };
  } catch {
    // Keep the map usable if the weather request fails.
  }
  return { message: "Historical weather is temporarily unavailable." };
}

function range(hours, key, unit) {
  const values = hours.map((hour) => hour[key]).filter(Number.isFinite);
  return values.length ? `${Math.min(...values)}–${Math.max(...values)} ${unit}` : "N/A";
}

export default async function WeatherSample() {
  const { sample, message } = await getWeatherSample();
  const provenance = sample?.provenance;
  return (
    <section id="weather" aria-labelledby="weather-title" className="mt-6 rounded-xl border border-stone-300 bg-white p-5 sm:p-6">
      <h2 id="weather-title" className="text-xl font-semibold">Chandigarh historical weather</h2>
      {message && <p className="mt-2 text-sm text-stone-700">{message}</p>}
      {sample && <>
        <p className="mt-2 text-sm text-stone-700">
          {provenance.sample_date_utc} (UTC) · {sample.hours.length} hourly estimates from the nearest ERA5-Land model grid cell.
          Historical snapshot. Current conditions are unknown.
        </p>
        <dl className="my-4 grid gap-2 sm:grid-cols-3">
          {[
            ["Air temperature", "temperature_c", "°C"],
            ["Relative humidity", "humidity_percent", "%"],
            ["Hourly precipitation", "precipitation_mm", "mm"],
          ].map(([label, key, unit]) => (
            <div key={key} className="rounded-md bg-stone-100 p-3">
              <dt className="text-xs text-stone-700">{label}</dt>
              <dd className="mt-1 font-semibold">{range(sample.hours, key, unit)}</dd>
            </div>
          ))}
        </dl>
        <EvidenceChart title={`Hourly temperature estimate · ${provenance.sample_date_utc} UTC`}
          data={sample.hours.map((hour) => ({ time: hour.valid_at.slice(11, 16), value: hour.temperature_c ?? null }))} />
        <details>
          <summary className="w-fit cursor-pointer rounded-sm text-sm font-semibold underline">View hourly estimates</summary>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <caption className="sr-only">Hourly weather estimates for {provenance.sample_date_utc}</caption>
              <thead><tr className="border-b border-stone-300">
                <th scope="col" className="p-2">Time (UTC)</th>
                <th scope="col" className="p-2">Temperature (°C)</th>
                <th scope="col" className="p-2">Humidity (%)</th>
                <th scope="col" className="p-2">Precipitation (mm)</th>
              </tr></thead>
              <tbody>
                {sample.hours.map((hour) => (
                  <tr key={hour.valid_at} className="border-b border-stone-200">
                    <th scope="row" className="p-2 font-medium">{new Date(hour.valid_at).toISOString().slice(11, 16)}</th>
                    <td className="p-2">{hour.temperature_c ?? "N/A"}</td>
                    <td className="p-2">{hour.humidity_percent ?? "N/A"}</td>
                    <td className="p-2">{hour.precipitation_mm ?? "N/A"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
        <p className="mt-4 text-xs leading-relaxed text-stone-700">
          Requested location {provenance.requested_location.latitude}, {provenance.requested_location.longitude}.
          Model grid centre {provenance.grid_center.latitude}, {provenance.grid_center.longitude}
          {" "}({(provenance.grid_center_distance_m / 1000).toFixed(1)} km away; {provenance.grid_center_within_pilot ? "inside" : "outside"} the approximate pilot outline).
          Coordinates are latitude, longitude.
          {" "}<a className="underline" href="https://open-meteo.com/en/docs/historical-weather-api">Open-Meteo historical weather</a>
          {" "}· Copernicus ERA5-Land · <a className="underline" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>
          {" "}· Retrieved {provenance.retrieved_at.slice(0, 10)} (UTC).
        </p>
      </>}
    </section>
  );
}
