import { fetchBackendGeoJSON } from "../backend-geojson";

export async function GET(request) {
  const resolution = new URL(request.url).searchParams.get("resolution") ?? "8";
  if (resolution !== "8" && resolution !== "9") {
    return Response.json({ detail: "Use resolution 8 or 9." }, { status: 422 });
  }

  return fetchBackendGeoJSON(`/api/cities/IN-CH/cells?resolution=${resolution}`,
    "Chandigarh pilot grid unavailable. Check the database load and API version.",
    "Chandigarh pilot grid unavailable. Check FastAPI and PostgreSQL.");
}

