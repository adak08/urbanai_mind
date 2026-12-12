const istTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  dateStyle: "medium",
  timeStyle: "short",
});

async function getPM25() {
  const apiBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  try {
    const response = await fetch(new URL("/api/cities/IN-CH/pm25-current", apiBaseUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(14000),
    });
    if (response.status === 404) return null;
    if (response.ok) return await response.json();
  } catch {
    // Keep the rest of the dashboard available during a station-feed outage.
  }
  return { message: "Chandigarh station readings are temporarily unavailable." };
}

const labels = { recent: "Recent reading", stale: "Stale reading", unavailable: "Unavailable" };

export default async function CurrentPM25() {
  const sample = await getPM25();
  if (!sample) return null;
  return (
    <section id="current-pm25" aria-labelledby="current-pm25-title" className="mb-6 rounded-xl border border-stone-300 bg-white p-5">
      <h2 id="current-pm25-title" className="text-xl font-semibold">Latest Chandigarh station PM2.5</h2>
      {sample.message ? <p className="mt-2 text-sm text-stone-700">{sample.message}</p> : <>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {sample.stations.map((station) => (
            <article key={station.location_id} className="rounded-md bg-stone-100 p-3">
              <h3 className="font-medium"><a className="underline" href={station.source_url}>{station.name}</a></h3>
              <p className="mt-1 text-lg font-semibold">
                {station.concentration_ug_m3 == null ? "N/A" : `${station.concentration_ug_m3} ${sample.unit}`}
              </p>
              <p className="mt-1 text-sm text-stone-700">
                <strong>{labels[station.status]}</strong>
                {station.valid_at && <> · <time dateTime={station.valid_at}>{istTime.format(new Date(station.valid_at))} IST</time></>}
              </p>
            </article>
          ))}
        </div>
        <p className="mt-3 text-xs leading-relaxed text-stone-700">
          Station measurements from Chandigarh Pollution Control Committee and Central Pollution Control Board, via OpenAQ.
          Averaging period unavailable. Local preview.
        </p>
      </>}
    </section>
  );
}
