import { randomBytes } from "node:crypto";
import { NextResponse } from "next/server";
import { COPILOT_REPORT_COOKIE, readReportToken } from "../../../reports/api";

const SESSION = "urbanmind_copilot_session";
const BASE = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
const UUID = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
const SESSION_FORMAT = /^[A-Za-z0-9_-]{43}$/;

async function forward(request, { params }) {
  const { segments = [] } = await params;
  const method = request.method;
  const stream = method === "POST" && segments.length === 1 && segments[0] === "query";
  const thread = segments.length === 1 && UUID.test(segments[0]) ? segments[0] : "";
  if (!(stream || (method === "GET" && !segments.length) || (thread && ["GET", "PATCH", "DELETE"].includes(method)))) {
    return NextResponse.json({ detail: "Copilot route unavailable." }, { status: 404 });
  }
  if (method !== "GET") {
    const origin = request.headers.get("origin");
    const host = request.headers.get("host");
    let sameOrigin = false;
    try {
      const parsed = new URL(origin);
      sameOrigin = ["http:", "https:"].includes(parsed.protocol) && parsed.host === host && parsed.origin === origin;
    } catch {
      // Browsers can send an opaque origin such as "null".
    }
    if (!sameOrigin || request.headers.get("sec-fetch-site") === "cross-site") {
      return NextResponse.json({ detail: "Foreign origin." }, { status: 403 });
    }
  }
  const existing = request.cookies.get(SESSION)?.value ?? "";
  const token = await readReportToken(COPILOT_REPORT_COOKIE);
  if (!SESSION_FORMAT.test(existing) && !token && method === "GET") {
    return NextResponse.json(thread ? { detail: "Conversation unavailable." } : [], {
      status: thread ? 404 : 200, headers: { "Cache-Control": "no-store" },
    });
  }
  const session = SESSION_FORMAT.test(existing) ? existing : randomBytes(32).toString("base64url");
  const headers = { "X-Copilot-Session": session, ...(token ? { Authorization: "Bearer " + token } : {}) };
  let body;
  if (["POST", "PATCH"].includes(method)) {
    body = await request.text();
    if (body.length > 8000) return NextResponse.json({ detail: "Request too large." }, { status: 413 });
    headers["Content-Type"] = "application/json";
  }
  const path = stream ? "/api/copilot/query/stream" :
    "/api/copilot/conversations" + (thread ? "/" + thread : "");
  try {
    const upstream = await fetch(new URL(path, BASE), {
      method, headers, body, cache: "no-store", redirect: "error",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(stream ? 40000 : 5000)]),
    });
    const response = new NextResponse(upstream.body, {
      status: upstream.status,
      headers: { "Cache-Control": "no-store", "X-Accel-Buffering": "no",
        "Content-Type": upstream.headers.get("content-type") ?? "application/json" },
    });
    if (!existing || upstream.ok) {
      const secure = !/^(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/i.test(request.headers.get("host") ?? "");
      response.cookies.set(SESSION, session, { path: "/copilot", httpOnly: true, sameSite: "strict", secure, maxAge: 604800 });
    }
    return response;
  } catch {
    return NextResponse.json({ detail: "City Copilot is temporarily unavailable." }, { status: 503 });
  }
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
