import "server-only";
import { cookies } from "next/headers";
import { accessPattern, accountAccess } from "../account/session-cookies";

export const LEGACY_REPORT_COOKIE = "urbanmind_report_access";
export const REPORT_COOKIE = "urbanmind_reporting_session";
export const COPILOT_REPORT_COOKIE = "urbanmind_copilot_access";
export function isReportToken(token) {
  return typeof token === "string" && token.length <= 1024 && /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token);
}

export async function readReportToken(name = REPORT_COOKIE) {
  const jar = await cookies();
  const access = jar.get(accountAccess)?.value ?? "";
  if (accessPattern.test(access)) return access;
  if (process.env.APP_ENV && process.env.APP_ENV !== "development") return null;
  const token = jar.get(name)?.value ?? (name === REPORT_COOKIE ? jar.get(LEGACY_REPORT_COOKIE)?.value : null);
  return isReportToken(token) ? token : null;
}

export async function callReportsApi(path, token, { timeoutMs = 5000, ...options } = {}) {
  const base = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  try {
    return await fetch(new URL(path, base), {
      ...options,
      headers: { Authorization: `Bearer ${token}`, ...options.headers },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch {
    return null;
  }
}

const PAGE_SIZE = 10;
const PAGE_LIMIT = Math.floor(2147483647 / PAGE_SIZE) + 1;

export async function loadReportPage(path, requestedPage) {
  const number = typeof requestedPage === "string" && /^\d+$/.test(requestedPage) ? Number(requestedPage) : 1;
  const page = number >= 1 && number <= PAGE_LIMIT ? number : 1;
  const token = await readReportToken();
  const separator = path.includes("?") ? "&" : "?";
  const result = token && await callReportsApi(`${path}${separator}limit=${PAGE_SIZE + 1}&offset=${(page - 1) * PAGE_SIZE}`, token);
  const expired = result?.status === 401 || result?.status === 403;
  const data = result?.ok ? await result.json().catch(() => null) : null;
  return {
    reports: Array.isArray(data) ? data.slice(0, PAGE_SIZE) : null,
    page,
    hasMore: page < PAGE_LIMIT && Array.isArray(data) && data.length > PAGE_SIZE,
    signedIn: Boolean(token) && !expired,
    expired,
    notFound: result?.status === 404,
  };
}
