"use server";

import { revalidatePath } from "next/cache";
import { callReportsApi, readReportToken } from "../../api";

const UUID = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;

export async function reviewMaintenanceFeedback(_previous, form) {
  const token = await readReportToken();
  const id = form.get("feedback");
  if (!token) return { error: "Sign in with official access." };
  if (typeof id !== "string" || !UUID.test(id)) return { error: "Invalid feedback reference." };
  const response = await callReportsApi(`/api/maintenance/feedback/${id}`, token, {
    method: "PATCH", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision: form.get("decision"), note: form.get("note"), evidence: form.get("evidence") || null }),
  });
  if (response?.ok) {
    revalidatePath("/reports");
    revalidatePath("/reports/official/maintenance");
    revalidatePath("/reports/official/priority");
    revalidatePath("/reports/official/map");
    return { saved: true };
  }
  const result = await response?.json().catch(() => null);
  return { error: typeof result?.detail === "string" ? result.detail : "Could not review feedback. Refresh the queue and try again." };
}

export async function maintenanceAction(_previous, data) {
  const token = await readReportToken();
  if (!token) return { error: "Sign in with official access." };
  const action = data.get("action");
  const incident = data.get("incident");
  let path;
  let options = {};
  if (action === "scenario") {
    path = "/api/maintenance/scenarios";
    options = { method: "POST", body: JSON.stringify({
      top_k: Number(data.get("count")), cell_id: data.get("cell") || null,
    }) };
  } else if (action === "draft" && UUID.test(incident)) {
    path = "/api/maintenance/incidents/" + incident + "/draft";
  } else if (action === "approve" && UUID.test(incident)) {
    path = "/api/maintenance/tasks";
    options = { method: "POST", body: JSON.stringify({
      incident_id: incident, reason: data.get("reason"), human_approved: data.has("approved"),
    }) };
  } else if (action === "transition" && UUID.test(data.get("task"))) {
    path = "/api/maintenance/tasks/" + data.get("task");
    options = { method: "PATCH", body: JSON.stringify({
      expected_version: Number(data.get("version")), status: data.get("status"),
      reason: data.get("reason"), evidence: data.get("evidence") || null,
    }) };
  } else return { error: "Enter a valid incident or task ID." };
  const response = await callReportsApi(path, token, { ...options, headers: { "Content-Type": "application/json" } });
  const result = await response?.json().catch(() => null);
  if (!response?.ok || !result) {
    return { error: typeof result?.detail === "string" ? result.detail : "Could not complete the maintenance request. Check the form and try again." };
  }
  if (action === "approve" || action === "transition") revalidatePath("/reports/official/maintenance");
  return { action, result };
}
