"use server";

import { callReportsApi } from "../../reports/api";
import { readAdminToken } from "./api";

const prefix = "/api/admin/city-ingestion";
const sourcePattern = /^[a-z0-9][a-z0-9-]{0,63}$/;
const idPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export async function updateIngestion(_previous, form) {
  const token = await readAdminToken();
  if (!token) return { error: "Sign in as an administrator." };
  const operation = form.get("operation");
  const source = form.get("source");
  const id = form.get("snapshot");
  const jsonPost = (data) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
  let response;
  if (operation === "sources") {
    response = await callReportsApi(`${prefix}/sources`, token);
  } else if (operation === "register") {
    if (!sourcePattern.test(source)) return { error: "Enter a valid source key." };
    const metadata = Object.fromEntries(["category", "title", "publisher", "source_url", "rights", "coverage"].map((key) => [key, form.get(key)]));
    const observed_on = form.get("observed_on") || null;
    const refresh_days = Number(form.get("refresh_days") || 0);
    response = await callReportsApi(`${prefix}/sources`, token, jsonPost({ source_key: source, ...metadata, observed_on, refresh_days }));
  } else if (operation === "upload" || operation === "snapshots" || operation === "refresh") {
    if (!sourcePattern.test(source)) return { error: "Enter a valid source key." };
    const path = `${prefix}/sources/${source}`;
    if (operation === "upload") {
      const format = form.get("format");
      const file = form.get("file");
      if (!file?.size || file.size > 4 * 1024 * 1024) return { error: "Choose a file up to 4 MiB in this form." };
      const payload = new FormData();
      payload.set("file", file);
      payload.set("options", form.get("options") || "{}");
      response = await callReportsApi(`${path}/snapshots?format_name=${encodeURIComponent(format)}`, token,
        { method: "POST", body: payload, timeoutMs: 35000 });
    } else {
      response = await callReportsApi(`${path}/${operation}`, token,
        operation === "refresh" ? { method: "POST", timeoutMs: 35000 } : undefined);
    }
  } else if (["preview", "review", "reject"].includes(operation)) {
    if (!idPattern.test(id)) return { error: "Enter a valid snapshot ID." };
    if (operation === "preview") {
      response = await callReportsApi(`${prefix}/snapshots/${id}/preview?assist=${form.get("assist") === "on"}`, token, { timeoutMs: 35000 });
      if (response?.ok) return { snapshot: id, data: await response.json() };
    } else if (operation === "reject") {
      response = await callReportsApi(`${prefix}/snapshots/${id}/reject`, token, jsonPost({ note: form.get("note") }));
    } else {
      if (form.get("approved") !== "on") return { error: "Confirm your review before publishing." };
      let mapping;
      try { mapping = JSON.parse(form.get("mapping")); } catch { return { error: "Enter valid mapping JSON." }; }
      response = await callReportsApi(`${prefix}/snapshots/${id}/review`, token,
        { ...jsonPost({ mapping, approved: true, note: form.get("note") }), timeoutMs: 35000 });
    }
  } else return { error: "Choose an ingestion action." };
  const data = await response?.json().catch(() => null);
  if (!response?.ok) return { error: typeof data?.detail === "string" ? data.detail : "The ingestion request could not be completed." };
  return { data };
}
