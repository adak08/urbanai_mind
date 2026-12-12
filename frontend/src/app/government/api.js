import "server-only";

export async function loadGovernmentDocuments() {
  try {
    const url = new URL("/api/cities/IN-CH/government/documents", process.env.API_BASE_URL ?? "http://127.0.0.1:8000");
    const response = await fetch(url, { cache: "no-store", redirect: "error", signal: AbortSignal.timeout(4000) });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}
