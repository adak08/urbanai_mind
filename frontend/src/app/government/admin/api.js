import "server-only";
import { cookies } from "next/headers";
import { isReportToken } from "../../reports/api";

export const LEGACY_ADMIN_COOKIE = "urbanmind_document_admin";
export const ADMIN_COOKIE = "urbanmind_admin_session";
export const ADMIN_PATH = "/government/admin";
export const ADMIN_ENDPOINT = "/api/admin/government/documents";

export async function readAdminToken() {
  const jar = await cookies();
  const token = jar.get(ADMIN_COOKIE)?.value ?? jar.get(LEGACY_ADMIN_COOKIE)?.value;
  return isReportToken(token) ? token : null;
}
