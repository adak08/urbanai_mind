"use server";

import { randomUUID } from "node:crypto";
import { revalidatePath } from "next/cache";
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { callReportsApi, COPILOT_REPORT_COOKIE, isReportToken, LEGACY_REPORT_COOKIE, readReportToken, REPORT_COOKIE } from "./api";
import { MAX_REPORT_PHOTO_BYTES } from "./photo-policy";

const COOKIE_OPTIONS = { httpOnly: true, sameSite: "strict", path: "/" };
const IDEMPOTENCY_KEY = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;

async function cookieOptions() {
  const host = (await headers()).get("host") ?? "";
  const loopback = /^(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/i.test(host);
  return { ...COOKIE_OPTIONS, secure: !loopback };
}

async function signInForRole(form, official) {
  const role = official ? "official" : "citizen";
  const supplied = form.get("token");
  const token = typeof supplied === "string" ? supplied.trim() : "";
  if (!isReportToken(token)) return { error: `Enter a valid ${role} JWT access token.` };

  const result = await callReportsApi(official ? "/api/reports?limit=1" : "/api/me/reports?limit=1", token);
  if (result?.status === 401 || result?.status === 403) {
    return { error: `${official ? "Official" : "Citizen"} access was denied. Check that your ${role} token is valid and has not expired.` };
  }
  if (!result?.ok) return { error: "Reporting access is temporarily unavailable. Try again shortly." };
  const jar = await cookies();
  const options = { ...await cookieOptions(), maxAge: 86400 };
  jar.set(LEGACY_REPORT_COOKIE, "", { ...options, path: "/reports", maxAge: 0 });
  jar.set(REPORT_COOKIE, token, options);
  jar.set(COPILOT_REPORT_COOKIE, token, { ...options, path: "/copilot" });
  redirect(official ? "/reports/official" : "/reports");
}

export async function signIn(_previous, form) {
  return signInForRole(form, false);
}

export async function signInOfficial(_previous, form) {
  return signInForRole(form, true);
}

export async function signOut(form) {
  const jar = await cookies();
  const options = { ...await cookieOptions(), maxAge: 0 };
  jar.set(LEGACY_REPORT_COOKIE, "", { ...options, path: "/reports" });
  jar.set(REPORT_COOKIE, "", options);
  jar.set(COPILOT_REPORT_COOKIE, "", { ...options, path: "/copilot" });
  redirect(form.get("area") === "official" ? "/reports/official" : "/reports");
}

export async function reviewReport(_previous, form) {
  const token = await readReportToken();
  if (!token) return { error: "Sign in with official access to review a report." };
  const reportId = form.get("reportId");
  const expected = form.get("expectedStatus");
  const decision = form.get("decision");
  const reason = form.get("reason");
  if (typeof reportId !== "string" || !IDEMPOTENCY_KEY.test(reportId) ||
      !["unverified", "needs_information"].includes(expected) ||
      !["needs_information", "verified", "rejected"].includes(decision) || expected === decision ||
      typeof reason !== "string" || !reason.trim() || reason.length > 500) {
    return { error: "Choose a review decision and enter a reason of up to 500 characters." };
  }
  const response = await callReportsApi(`/api/reports/${reportId}/review`, token, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expected_status: expected, decision, reason: reason.trim() }),
  });
  if (response?.ok) {
    revalidatePath("/reports/official");
    revalidatePath("/reports");
    return { saved: true };
  }
  if (response?.status === 401 || response?.status === 403) return { error: "Sign in with an active official token." };
  if (response?.status === 409) return { error: "This report has changed. Reload the queue before reviewing it." };
  return { error: "Could not save this review. Refresh the queue before retrying." };
}

export async function sendMaintenanceFeedback(_previous, form) {
  const token = await readReportToken();
  const reportId = form.get("reportId");
  if (!token) return { error: "Sign in to send feedback on your report." };
  if (typeof reportId !== "string" || !IDEMPOTENCY_KEY.test(reportId)) return { error: "Invalid report." };
  const response = await callReportsApi(`/api/maintenance/reports/${reportId}/feedback`, token, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ closure_version: Number(form.get("version")), outcome: form.get("outcome"), note: form.get("note") }),
  });
  if (response?.ok) {
    revalidatePath("/reports");
    revalidatePath("/reports/official/maintenance");
    return { saved: true };
  }
  const result = await response?.json().catch(() => null);
  return { error: typeof result?.detail === "string" ? result.detail : "Could not send feedback. Check your account and try again." };
}

export async function decideIncident(_previous, form) {
  const token = await readReportToken();
  if (!token) return { error: "Sign in with an active official token." };

  const reportId = form.get("reportId");
  const requestId = form.get("requestId");
  const candidateId = form.get("candidateId");
  const action = form.get("decision");
  const reportVersion = form.get("reportVersion");
  const candidateVersion = form.get("candidateVersion");
  const reason = typeof form.get("reason") === "string" ? form.get("reason").trim() : "";
  if (![reportId, requestId].every((value) => typeof value === "string" && IDEMPOTENCY_KEY.test(value)) ||
      !["create", "link", "unlink"].includes(action) || !reason || reason.length > 500 || !/^\d+$/.test(reportVersion) ||
      (action === "link" && (typeof candidateId !== "string" || !IDEMPOTENCY_KEY.test(candidateId) || !/^\d+$/.test(candidateVersion)))) {
    return { error: "Choose a report and enter a reason of up to 500 characters." };
  }
  const payload = { action, reason, expected_version: Number(reportVersion) };
  if (action === "link") {
    payload.candidate_id = candidateId;
    payload.expected_candidate_version = Number(candidateVersion);
  }
  const response = await callReportsApi(`/api/reports/${reportId}/incident`, token, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", "Idempotency-Key": requestId },
    body: JSON.stringify(payload),
  });
  if (response?.ok) {
    revalidatePath(`/reports/official/${reportId}/nearby`);
    revalidatePath("/reports/official/priority");
    revalidatePath("/reports/official/map");
    revalidatePath("/reports/official/maintenance");
    return { saved: true };
  }
  if (response?.status === 401 || response?.status === 403) return { error: "Sign in with an active official token." };
  if (response?.status === 409) {
    const result = await response.json().catch(() => null);
    return { error: result?.detail ?? "The reports changed. Reload the comparison and try again." };
  }
  return { error: "Could not save the incident decision. Check the comparison before retrying." };
}

export async function reviewInspection(_previous, form) {
  const token = await readReportToken();
  if (!token) return { error: "Sign in with an active official token." };
  const reportId = form.get("reportId");
  const requestId = form.get("requestId");
  if (![reportId, requestId].every((value) => typeof value === "string" && IDEMPOTENCY_KEY.test(value))) {
    return { error: "Reload the review queue and try again." };
  }
  const facilityStatus = form.get("facilityStatus");
  const payload = {
    severity: form.get("severity"),
    reason: form.get("reason"),
    facility_status: facilityStatus,
  };
  if (facilityStatus !== "unknown") payload.facility_source = form.get("facilitySource");
  if (facilityStatus === "identified") {
    for (const [field, key] of [["latitude", "facility_latitude"], ["longitude", "facility_longitude"]]) {
      const value = form.get(field);
      if (typeof value !== "string" || !value.trim() || !Number.isFinite(Number(value))) {
        return { error: "Enter both facility coordinates." };
      }
      payload[key] = Number(value);
    }
    payload.facility_name = form.get("facilityName");
  }
  const response = await callReportsApi(`/api/reports/${reportId}/inspection-review`, token, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": requestId },
    body: JSON.stringify(payload),
  });
  if (response?.ok) {
    revalidatePath("/reports/official");
    revalidatePath(`/reports/official/${reportId}/nearby`);
    revalidatePath("/reports/official/priority");
    return { saved: true };
  }
  if (response?.status === 401 || response?.status === 403) return { error: "Sign in with an active official token." };
  const result = await response?.json().catch(() => null);
  return { error: typeof result?.detail === "string" ? result.detail : "Review the inputs and try saving again." };
}

export async function submitReport(_previous, form) {
  const reportKey = form.get("requestKey");
  const validKey = typeof reportKey === "string" && IDEMPOTENCY_KEY.test(reportKey);
  const fail = (error) => ({ error, nextDraft: validKey ? reportKey : randomUUID() });
  const token = await readReportToken();
  if (!token) return fail("Your session ended. Sign in again to submit a report.");

  if (!validKey) return fail("The submission ID was reset. Please retry.");
  const description = form.get("description");
  if (typeof description !== "string" || !description.trim() || description.length > 2000) {
    return fail("Enter a description between 1 and 2,000 characters.");
  }
  const observed = form.get("observedAt");
  if (observed && (typeof observed !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(observed))) {
    return fail("Enter a valid observation date and time in IST.");
  }

  const payload = { description: description.trim() };
  const category = form.get("category");
  if (category) payload.category = category;
  if (observed) payload.observed_at = `${observed}:00+05:30`;

  const latitude = form.get("latitude");
  const longitude = form.get("longitude");
  const confirmed = form.get("confirmed") === "on";
  if (latitude || longitude || confirmed) {
    if (
      typeof latitude !== "string" || !latitude.trim() || !Number.isFinite(Number(latitude)) ||
      typeof longitude !== "string" || !longitude.trim() || !Number.isFinite(Number(longitude))
    ) {
      return fail("Enter both coordinates or remove the optional pin.");
    }
    if (!confirmed) return fail("Confirm the pin before you submit it.");
    payload.location = { latitude: Number(latitude), longitude: Number(longitude), confirmed: true };
    if (form.get("locationSource") === "gps") {
      const accuracy = form.get("locationAccuracy");
      if (typeof accuracy !== "string" || !accuracy.trim() || !Number.isFinite(Number(accuracy)) || Number(accuracy) < 0) {
        return fail("Device location accuracy is missing. Try again or use a manual pin.");
      }
      payload.location.source = "gps";
      payload.location.accuracy_m = Number(accuracy);
    }
  }

  const photo = form.get("photo");
  let endpoint = "/api/reports";
  let body = JSON.stringify(payload);
  const requestHeaders = { "Idempotency-Key": reportKey };
  if (photo instanceof File && photo.size > 0) {
    if (photo.size > MAX_REPORT_PHOTO_BYTES) return fail("Photo must be 4 MiB or smaller.");
    const multipart = new FormData();
    multipart.set("report", body);
    multipart.set("photo", photo);
    body = multipart;
    endpoint = "/api/reports/with-photo";
  } else {
    requestHeaders["Content-Type"] = "application/json";
  }
  const result = await callReportsApi(endpoint, token, {
    method: "POST",
    headers: requestHeaders,
    body,
    timeoutMs: endpoint === "/api/reports" ? 5000 : 15000,
  });
  if (result?.ok) {
    const report = await result.json().catch(() => null);
    if (report?.id && IDEMPOTENCY_KEY.test(report.id)) {
      revalidatePath("/reports");
      return { reportId: report.id, nextDraft: randomUUID() };
    }
  }
  switch (result?.status) {
    case 401:
    case 403:
      return fail("Your citizen access was denied or expired. Sign out and sign in again.");
    case 409:
      return fail("This submission ID has already been used. Check My reports before starting a new draft.");
    case 413:
    case 415:
    case 422: {
      const body = await result.json().catch(() => null);
      return fail(typeof body?.detail === "string" ? body.detail : "Check the description, observation time, category and pin.");
    }
    case 429:
      return fail("Submission limit reached. Wait up to ten minutes before submitting another report.");
    default:
      return fail("The submission could not be checked. Retry the same draft to avoid creating a duplicate.");
  }
}
