import { fetchBackendGeoJSON } from "../backend-geojson";

export async function GET() {
  return fetchBackendGeoJSON("/api/cities/IN-CH/sidewalk-sample",
    "Historical sidewalk sample has not been loaded.",
    "Historical sidewalk sample unavailable. Check FastAPI and PostgreSQL.");
}
