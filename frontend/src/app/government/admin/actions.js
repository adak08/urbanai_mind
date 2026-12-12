"use server";

import { revalidatePath } from "next/cache";
import { cookies, headers } from "next/headers";
import { callReportsApi, isReportToken } from "../../reports/api";
import { ADMIN_COOKIE, ADMIN_ENDPOINT, ADMIN_PATH, LEGACY_ADMIN_COOKIE, readAdminToken } from "./api";

async function cookieOptions() {
  const host = (await headers()).get("host") ?? "";
  return {
    httpOnly: true, sameSite: "strict", path: "/", maxAge: 86400,
    secure: !/^(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/i.test(host),
  };
}

export async function signInAdmin(_previous, form) {
  const field = form.get("token");
  const token = typeof field === "string" ? field.trim() : "";
  if (!isReportToken(token)) return { error: "Enter an administrator access token." };
  const response = await callReportsApi(ADMIN_ENDPOINT, token);
  if (!response?.ok) {
    return { error: [401, 403].includes(response?.status) ?
      "Administrator access was denied. Check that the token is valid." : "The document index is temporarily unavailable." };
  }
  const jar = await cookies();
  const options = await cookieOptions();
  jar.set(LEGACY_ADMIN_COOKIE, "", { ...options, path: ADMIN_PATH, maxAge: 0 });
  jar.set(ADMIN_COOKIE, token, options);
  revalidatePath(ADMIN_PATH);
  return {};
}

export async function signOutAdmin() {
  const jar = await cookies();
  const options = { ...await cookieOptions(), maxAge: 0 };
  jar.set(LEGACY_ADMIN_COOKIE, "", { ...options, path: ADMIN_PATH });
  jar.set(ADMIN_COOKIE, "", options);
  revalidatePath(ADMIN_PATH);
}

async function documentResult(response, message) {
  if (response?.ok) {
    revalidatePath(ADMIN_PATH);
    revalidatePath("/government");
    revalidatePath("/copilot");
    return { message };
  }
  const data = await response?.json().catch(() => null);
  return { error: typeof data?.detail === "string" ? data.detail : "Unable to update the document index." };
}

export async function uploadPdf(_previous, form) {
  const token = await readAdminToken();
  if (!token) return { error: "Sign in as a document administrator." };
  const pdf = form.get("pdf");
  if (!(pdf instanceof File) || !pdf.size || pdf.size > 4 * 1024 * 1024) {
    return { error: "Choose one PDF of at most 4 MiB." };
  }
  if (form.get("reviewed") !== "on") return { error: "Confirm that you reviewed the official source." };
  const upload = new FormData();
  upload.set("pdf", pdf, pdf.name);
  upload.set("metadata", JSON.stringify({
    source_key: form.get("source_key"), title: form.get("title"), publisher: form.get("publisher"),
    source_version: form.get("source_version"), source_url: form.get("source_url"),
    financial_year: form.get("financial_year") || null, published_on: form.get("published_on") || null,
    reviewed: true, ocr: form.get("ocr") === "on",
  }));
  const response = await callReportsApi(ADMIN_ENDPOINT, token, { method: "POST", body: upload, timeoutMs: 30000 });
  return documentResult(response, "PDF indexed and available in Copilot.");
}

export async function changeVisibility(_previous, form) {
  const token = await readAdminToken();
  if (!token) return { error: "Sign in as a document administrator." };
  const source = form.get("source_key");
  const action = form.get("action");
  if (typeof source !== "string" || !/^[a-z0-9][a-z0-9-]{0,99}$/.test(source) ||
      (action !== "restore" && (action !== "withdraw" || form.get("confirmed") !== "on"))) {
    return { error: "Confirm which document to update." };
  }
  const response = await callReportsApi(`${ADMIN_ENDPOINT}/${source}/visibility`, token, {
    method: "PATCH", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ published: action === "restore" }),
  });
  return documentResult(response, action === "restore" ? "PDF restored to search." : "PDF removed from search.");
}
