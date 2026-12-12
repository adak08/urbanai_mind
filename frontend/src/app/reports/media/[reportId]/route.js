import { callReportsApi, readReportToken } from "../../api";

const UUID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const headers = { "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" };

export async function GET(_request, { params }) {
  const { reportId } = await params;
  const token = await readReportToken();
  if (!token) return new Response("Sign in to view this photo.", { status: 401, headers });
  if (!UUID.test(reportId)) return new Response("Photo not found.", { status: 404, headers });
  const result = await callReportsApi(`/api/reports/${reportId}/photo`, token);
  if (result?.ok && result.headers.get("content-type") === "image/jpeg") {
    return new Response(result.body, { headers: { ...headers, "Content-Type": "image/jpeg" } });
  }
  if (result?.status === 401) return new Response("Sign in to view this photo.", { status: 401, headers });
  if (result?.status === 404) return new Response("Photo not found.", { status: 404, headers });
  return new Response("Photo unavailable.", { status: 503, headers });
}
