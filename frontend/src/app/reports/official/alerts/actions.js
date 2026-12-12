"use server";

import { revalidatePath } from "next/cache";
import { callReportsApi, readReportToken } from "../../api";

export async function reviewAlert(_previous, form) {
  const token = await readReportToken();
  const id = form.get("alert");
  const action = form.get("decision");
  const reason = form.get("reason");
  if (!token) return { error: "Sign in with official access." };
  if (typeof id !== "string" || !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(id) ||
      !["acknowledge", "retract"].includes(action) || typeof reason !== "string" || !reason.trim() || reason.length > 500) {
    return { error: "Choose a decision and enter a reason of up to 500 characters." };
  }
  const response = await callReportsApi(`/api/cities/IN-CH/early-warnings/${id}/${action}`, token, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reason }),
  });
  if (response?.ok) {
    revalidatePath("/reports/official/alerts");
    revalidatePath("/reports/official/maintenance");
    revalidatePath("/early-warnings");
    return { saved: true };
  }
  const data = await response?.json().catch(() => null);
  return { error: typeof data?.detail === "string" ? data.detail : "Could not save the alert review." };
}
