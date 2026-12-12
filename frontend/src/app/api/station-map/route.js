import { fetchBackendGeoJSON } from "../backend-geojson";

export async function GET() {
  return fetchBackendGeoJSON("/api/cities/IN-CH/station-map", "Station observations unavailable.", "Station map unavailable.");
}
