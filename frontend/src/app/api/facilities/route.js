import { fetchBackendGeoJSON } from "../backend-geojson";

export async function GET() {
  return fetchBackendGeoJSON("/api/cities/IN-CH/facilities", "Facility snapshot unavailable.", "Facility inventory unavailable.");
}
