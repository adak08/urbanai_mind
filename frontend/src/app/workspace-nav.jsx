import { readAdminToken } from "./government/admin/api";
import { callReportsApi, readReportToken } from "./reports/api";
import WorkspaceShell from "./workspace-shell";

async function validatedRole(token) {
  if (!token) return null;
  const response = await callReportsApi("/api/me/access", token, { timeoutMs: 2000 });
  return response?.ok ? (await response.json().catch(() => null))?.role : null;
}

export default async function WorkspaceNav({ children }) {
  const [report, admin] = await Promise.all([readReportToken(), readAdminToken()]);
  const roleRequest = validatedRole(report);
  const [role, administrator] = await Promise.all([roleRequest, admin === report ? roleRequest : validatedRole(admin)]);
  return <WorkspaceShell role={role} administrator={administrator === "admin"}>{children}</WorkspaceShell>;
}
