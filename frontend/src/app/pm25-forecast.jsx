export default async function PM25Forecast() {
  let forecast;
  try {
    const response = await fetch(new URL("/api/cities/IN-CH/pm25-forecast",
      process.env.API_BASE_URL ?? "http://127.0.0.1:8000"), {
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000),
    });
    if (response.status === 404) return null;
    if (response.ok) forecast = await response.json();
  } catch {
    // Keep the observational panels available during provider failures.
  }
  return (
    <section className="mb-6 rounded-xl border border-stone-300 bg-white p-5" aria-labelledby="pm25-forecast-title">
      <h2 id="pm25-forecast-title" className="text-lg font-semibold">Six-hour PM2.5 forecast</h2>
      {forecast ? <>
        <p className="mt-2 text-2xl font-semibold">{forecast.concentration_ug_m3} {forecast.unit}</p>
        <p className="mt-2 text-sm text-stone-700">Target time <time dateTime={forecast.target_at}>{forecast.target_at}</time></p>
        <p className="mt-1 text-sm text-stone-700">
          Coarse model prediction for the Chandigarh reference point. Model issue time and uncertainty unavailable.
        </p>
        <a className="mt-2 inline-block text-sm text-emerald-900 underline" href={forecast.source_url}>{forecast.source}</a>
      </> : <p className="mt-2 text-sm text-stone-700">Forecast unavailable.</p>}
    </section>
  );
}
