const categories = new Set(["demographics", "roads", "footpaths", "drainage", "water_quality", "projects"]);

export async function GET(request) {
  const query = request.nextUrl.searchParams;
  const category = query.get("category");
  const cell = query.get("cell");
  if ((category && !categories.has(category)) || (cell && !/^8[89][0-9a-f]{13}$/.test(cell))) {
    return Response.json({ detail: "Invalid city profile filter." }, { status: 400 });
  }
  const resource = category ? "/records" : cell ? `/cells/${cell}` : "";
  const url = new URL(`/api/cities/IN-CH/profile${resource}`, process.env.API_BASE_URL ?? "http://127.0.0.1:8000");
  if (category) {
    url.searchParams.set("category", category);
    if (cell) url.searchParams.set("cell", cell);
    url.searchParams.set("limit", ["roads", "footpaths", "drainage"].includes(category) ? "2500" : "100");
  }
  try {
    const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(5000) });
    return Response.json(await response.json(), { status: response.status });
  } catch {
    return Response.json({ detail: "City profile is unavailable." }, { status: 503 });
  }
}
