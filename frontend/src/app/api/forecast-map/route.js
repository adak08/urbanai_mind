import { fetchBackendGeoJSON } from "../backend-geojson";

export async function GET() {
  return fetchBackendGeoJSON("/api/cities/IN-CH/pm25-forecast", "Forecast unavailable.", "CAMS forecast unavailable.");
}
