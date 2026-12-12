const istTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  dateStyle: "medium",
  timeStyle: "short",
});

async function getCurrentWeather() {
  const apiBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  try {
    const response = await fetch(new URL("/api/cities/IN-CH/weather-current", apiBaseUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(4500),
    });
    if (response.ok) return await response.json();
  } catch {
    // A weather outage should leave the rest of the dashboard available.
  }
  return null;
}

export default async function CurrentWeather() {
  const weather = await getCurrentWeather();
  return (
    <section id="current-weather" aria-labelledby="current-weather-title" className="mb-6 rounded-xl border border-stone-300 bg-white p-5">
      <h2 id="current-weather-title" className="text-xl font-semibold">Current Chandigarh weather</h2>
      <p className="mt-2 text-sm text-stone-700">
        <strong>{weather ? (weather.status === "stale" ? "Stale estimate" : "Model estimate") : "Unavailable"}</strong>
        {weather && <> · Valid <time dateTime={weather.valid_at}>{istTime.format(new Date(weather.valid_at))} IST</time></>}
      </p>
      <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ["Air temperature", "temperature_2m"],
          ["Relative humidity", "relative_humidity_2m"],
          ["Wind speed", "wind_speed_10m"],
          ["Precipitation (15 min)", "precipitation"],
        ].map(([label, key]) => (
          <div key={key} className="rounded-md bg-stone-100 p-3">
            <dt className="text-xs text-stone-700">{label}</dt>
            <dd className="mt-1 text-lg font-semibold">
              {weather?.values[key] == null ? "N/A" : `${weather.values[key]} ${weather.units[key]}`}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-xs leading-relaxed text-stone-700">
        <a className="underline" href="https://open-meteo.com/en/docs">Open-Meteo</a> ·{" "}
        <a className="underline" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>
        {weather && <> · Requested latitude {weather.requested_location.latitude}, longitude {weather.requested_location.longitude}
          {" "}· Model grid centre {weather.grid_center.latitude}, {weather.grid_center.longitude} (latitude, longitude)
        </>}
      </p>
    </section>
  );
}
