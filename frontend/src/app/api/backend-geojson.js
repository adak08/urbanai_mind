export async function fetchBackendGeoJSON(path, missingMessage, unavailableMessage) {
  try {
    const apiBase = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
    const result = await fetch(new URL(path, apiBase), {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });

    if (!result.ok) {
      const missing = result.status === 404;
      return Response.json({ detail: missing ? missingMessage : unavailableMessage }, {
        status: missing ? 404 : 503,
      });
    }

    return new Response(result.body, { headers: { "Content-Type": "application/geo+json" } });
  } catch {
    return Response.json({ detail: unavailableMessage }, { status: 503 });
  }
}
