import { NextResponse } from "next/server";
import {
  accessPattern, accountAccess, accountPublicOrigin, accountRefresh, cookieOptions, isLocalAccountAlias, refreshPath, trustedOrigin,
} from "../../../account/session-cookies";

const base = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
const paths = new Map([
  ["register", ["POST"]], ["forgot", ["POST"]], ["password/activate", ["POST"]], ["password/reset", ["POST"]],
  ["login", ["POST"]], ["mfa", ["POST"]], ["refresh", ["POST"]], ["logout", ["POST"]], ["profile", ["GET", "PATCH"]],
  ["sessions", ["GET", "DELETE"]], ["password-change", ["POST"]], ["admin/invite", ["POST"]],
  ["admin/accounts", ["GET"]], ["admin/audit", ["GET"]], ["notifications", ["GET"]],
]);
const ids = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const refreshPattern = /^umr_[a-zA-Z0-9_-]{43}$/;
const privateHeaders = { "Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer" };
function respond(value, status = 200, upstream) {
  const headers = new Headers(privateHeaders);
  for (const name of ["X-Request-ID", "Retry-After"]) {
    const value = upstream?.headers.get(name);
    if (value) headers.set(name, value);
  }
  return NextResponse.json(value, { status, headers });
}
const oauthCookie = "urban-oidc-context";
const googleCallbackPath = "/api/account/google/callback";

function setCookies(request, response, tokens) {
  response.cookies.set(accountAccess, tokens?.access_token ?? "", cookieOptions(request, "/", tokens?.expires_in ?? 0));
  response.cookies.set(accountRefresh, tokens?.refresh_token ?? "", cookieOptions(request, refreshPath, tokens?.refresh_expires_in ?? 0));
  return response;
}

async function google(request, path) {
  const publicOrigin = accountPublicOrigin;
  const settings = { ...cookieOptions(request, "/api/account/google", 300), sameSite: "lax" };
  const back = () => NextResponse.redirect(new URL("/account?oauth_error=1", publicOrigin), { headers: privateHeaders });
  try {
    const start = path === "google/start";
    if (start && request.headers.get("sec-fetch-site") === "cross-site") return respond({ detail: "Foreign origin." }, 403);
    if (isLocalAccountAlias(request.headers.get("host"), request.nextUrl.protocol)) {
      if (!start) return back();
      // The host-only state cookie must be created on the callback host.
      return NextResponse.redirect(new URL("/api/account/google/start", publicOrigin), { headers: privateHeaders });
    }
    const query = request.nextUrl.searchParams;
    const body = start ? undefined : JSON.stringify({
      code: query.get("code"), state: query.get("state"), context: request.cookies.get(oauthCookie)?.value,
    });
    const upstream = await fetch(new URL(`/api/account/google/${start ? "start" : "finish"}`, base),
      { method: "POST", headers: { "Content-Type": "application/json" }, body, cache: "no-store",
        redirect: "error", signal: AbortSignal.timeout(15000) });
    if (!upstream.ok) return back();
    const output = await upstream.json();
    if (start) {
      const authorization = new URL(output.authorization_url);
      if (authorization.origin !== "https://accounts.google.com" || authorization.pathname !== "/o/oauth2/v2/auth") return back();
      const callbacks = authorization.searchParams.getAll("redirect_uri");
      if (callbacks.length !== 1 || callbacks[0] !== new URL(googleCallbackPath, publicOrigin).href) return back();
      const response = NextResponse.redirect(authorization, { headers: privateHeaders });
      response.cookies.set(oauthCookie, output.context, settings);
      return response;
    }
    if (!accessPattern.test(output.access_token) || !refreshPattern.test(output.refresh_token)) return back();
    const response = setCookies(request, NextResponse.redirect(new URL("/account?mode=profile", publicOrigin), { headers: privateHeaders }), output);
    response.cookies.set(oauthCookie, "", { ...settings, maxAge: 0 });
    return response;
  } catch { return back(); }
}

async function forward(request, { params }) {
  const { segments } = await params;
  const path = segments.join("/");
  const method = request.method;
  const access = request.cookies.get(accountAccess)?.value ?? "";
  const refresh = request.cookies.get(accountRefresh)?.value ?? "";
  if (method === "GET" && ["google/start", "google/callback"].includes(path)) return google(request, path);
  if (path === "status" && method === "GET") return respond({ refresh_needed: !accessPattern.test(access) && refreshPattern.test(refresh) });
  if (method !== "GET" && !trustedOrigin(request)) return respond({ detail: "Foreign origin." }, 403);

  const revoke = segments.length === 2 && segments[0] === "sessions" && ids.test(segments[1]) && method === "DELETE";
  const manage = segments.length === 3 && segments[0] === "admin" && segments[1] === "accounts" && ids.test(segments[2]) && method === "PATCH";
  const roleChange = segments.length === 4 && segments[0] === "admin" && segments[1] === "accounts" &&
    ids.test(segments[2]) && segments[3] === "role" && method === "PATCH";
  const markRead = segments.length === 2 && segments[0] === "notifications" && /^\d{1,16}$/.test(segments[1]) && method === "PATCH";
  if (!(paths.get(path)?.includes(method) || revoke || manage || roleChange || markRead)) return respond({ detail: "Account route unavailable." }, 404);
  const headers = {};
  if (accessPattern.test(access)) headers.Authorization = `Bearer ${access}`;
  let body;
  if (path === "refresh" || path === "logout") {
    if (!refreshPattern.test(refresh)) return setCookies(request, respond({}, path === "logout" ? 200 : 401));
    body = JSON.stringify({ refresh_token: refresh });
  } else if (method === "POST" || (method === "PATCH" && !markRead)) {
    if (!request.headers.get("content-type")?.startsWith("application/json")) return respond({ detail: "Send JSON." }, 415);
    const declared = Number(request.headers.get("content-length"));
    if (!Number.isSafeInteger(declared) || declared < 1 || declared > 4096) return respond({ detail: "Invalid request size." }, 413);
    body = await request.text();
    if (body.length > 4096) return respond({ detail: "Request too large." }, 413);
  }
  if (body) headers["Content-Type"] = "application/json";
  try {
    const target = new URL("/api/account/" + path, base);
    if (path === "notifications" || path === "admin/audit" || path === "admin/accounts") {
      const key = path === "admin/accounts" ? "offset" : "before";
      const value = request.nextUrl.searchParams.get(key);
      if (value && /^\d{1,16}$/.test(value)) target.searchParams.set(key, value);
    }
    const upstream = await fetch(target, {
      method, headers, body, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(12000),
    });
    const payload = upstream.status === 204 ? {} : await upstream.json();
    if (!upstream.ok) {
      const response = respond({ detail: typeof payload.detail === "string" ? payload.detail : "Check the submitted information." }, upstream.status, upstream);
      return path === "refresh" && upstream.status === 401 ? setCookies(request, response) : response;
    }
    if (payload.access_token) {
      if (!accessPattern.test(payload.access_token) || !refreshPattern.test(payload.refresh_token)) return respond({ detail: "Sign-in unavailable." }, 503);
      return setCookies(request, respond({ signed_in: true }, 200, upstream), payload);
    }
    const response = respond(payload, upstream.status === 204 ? 200 : upstream.status, upstream);
    if (["logout", "password-change"].includes(path) || (path === "sessions" && method === "DELETE")) return setCookies(request, response);
    return response;
  } catch { return respond({ detail: "Account service is temporarily unavailable." }, 503); }
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
