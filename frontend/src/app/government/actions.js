"use server";

export async function askGovernment(_previous, data) {
  const question = data.get("question");
  const sourceKey = data.get("sourceKey");
  if (typeof question !== "string" || question.trim().length < 3 || question.length > 300) {
    return { error: "Enter a question between 3 and 300 characters." };
  }
  try {
    const url = new URL("/api/cities/IN-CH/government/ask", process.env.API_BASE_URL ?? "http://127.0.0.1:8000");
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: question.trim(), source_key: sourceKey || null }),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(5000),
    });
    if (response.ok) return { result: await response.json(), question: question.trim(), sourceKey };
  } catch {
    // Preserve the question so the user can retry when the API is reachable.
  }
  return { error: "Government document search is temporarily unavailable.", question, sourceKey };
}
