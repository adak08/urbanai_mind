const timeFormat = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

async function getSample() {
  const apiBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  try {
    const response = await fetch(new URL("/api/cities/IN-CH/pm25-sample", apiBaseUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (response.ok) return await response.json();
    if (response.status === 404) return null;
  } catch {
    // A temporary API outage should leave the rest of the dashboard available.
  }
  return { message: "Archived station readings are temporarily unavailable." };
}

export default async function PM25Sample() {
  const sample = await getSample();
  if (!sample) return null;
  return (
    <section id="air-quality" aria-labelledby="air-quality-title" className="mt-6 rounded-xl border border-stone-300 bg-white p-5 sm:p-6">
      <h2 id="air-quality-title" className="text-xl font-semibold">Chandigarh archived PM2.5</h2>
      {sample.message ? <p className="mt-2 text-sm text-stone-700">{sample.message}</p> : <>
        <p className="mt-2 text-sm text-stone-700">
          Historical station readings. Current conditions are unknown. Averaging window and provider quality flags are unavailable.
        </p>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          {sample.stations.map((station) => (
            <article key={station.sha256} className="min-w-0 rounded-lg border border-stone-200 p-4">
              <h3 className="font-semibold">{station.station_name}</h3>
              <p className="mt-1 text-sm text-stone-700">{station.local_day} (IST) · Sensor {station.sensor_id}</p>
              <p className="mt-1 text-sm text-stone-700">
                {station.reading_count} of {station.slots.length} quarter-hour timestamps · {station.slots.length - station.reading_count} missing
              </p>
              <p className="mt-1 text-xs text-stone-700">Latitude {station.latitude}, longitude {station.longitude}</p>
              <details className="mt-3">
                <summary className="w-fit cursor-pointer text-sm font-semibold underline">View station readings</summary>
                <div tabIndex={0} role="region" aria-label={`PM2.5 readings from ${station.station_name}`} className="mt-2 max-h-64 overflow-auto">
                  <table className="w-full text-left text-sm">
                    <thead className="sticky top-0 bg-white"><tr className="border-b border-stone-300">
                      <th scope="col" className="p-2">Time (IST)</th>
                      <th scope="col" className="p-2">PM2.5 ({sample.unit})</th>
                    </tr></thead>
                    <tbody>
                      {station.slots.map((slot) => (
                        <tr key={slot.observed_at} className="border-b border-stone-100">
                          <th scope="row" className="p-2 font-medium">{timeFormat.format(new Date(slot.observed_at))}</th>
                          <td className="p-2">{slot.concentration_ug_m3 ?? "N/A"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
              <p className="mt-3 text-xs text-stone-700">
                <a className="underline" href={`https://explore.openaq.org/locations/${station.location_id}`}>Station source</a>
                {" "}· Retrieved {station.retrieved_at.slice(0, 10)} (UTC)
              </p>
            </article>
          ))}
        </div>
        <p className="mt-4 text-xs text-stone-700">Chandigarh Pollution Control Committee and Central Pollution Control Board, via OpenAQ. Local archive preview.</p>
      </>}
    </section>
  );
}
