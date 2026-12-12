import { cookies } from "next/headers";
import { loadGovernmentDocuments } from "../government/api";
import CopilotChat from "./copilot-chat";
import "./copilot.css";
import "katex/dist/katex.min.css";

export const metadata = { title: "City Copilot | UrbanMind AI" };

export default async function CopilotPage({ searchParams }) {
  const [documents, parameters, jar] = await Promise.all([loadGovernmentDocuments(), searchParams, cookies()]);
  const alert = typeof parameters?.alert === "string" && /^[a-f0-9-]{36}$/i.test(parameters.alert) ? parameters.alert : "";
  const incident = typeof parameters?.incident === "string" && /^[a-f0-9-]{36}$/i.test(parameters.incident) ? parameters.incident : "";
  const report = typeof parameters?.report === "string" && /^[a-f0-9-]{36}$/i.test(parameters.report) ? parameters.report : "";
  const cell = typeof parameters?.cell === "string" && /^8[89][0-9a-f]{13}$/.test(parameters.cell) ? parameters.cell : "";
  const handoff = Boolean(alert || incident || report || cell || parameters?.new);
  const selected = parameters?.chat ?? (!handoff ? jar.get("urbanmind_copilot_conversation")?.value : "");
  const initialThread = typeof selected === "string" && /^[a-f0-9-]{36}$/i.test(selected) ? selected : "";
  return <CopilotChat documents={documents ?? []} initialThread={initialThread} alert={alert} incident={incident} report={report}
    alertKind={parameters?.kind === "reports" ? "reports" : "station"} cell={cell} profile={parameters?.profile === "1"} />;
}
