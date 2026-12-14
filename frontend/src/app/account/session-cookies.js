import "server-only";

export const accountAccess = process.env.APP_ENV && process.env.APP_ENV !== "development" ? "__Host-urban-access" : "urban-account-access";
export const accountRefresh = process.env.APP_ENV && process.env.APP_ENV !== "development" ? "__Secure-urban-refresh" : "urban-account-refresh";
export const refreshPath = "/api/account";
export const accessPattern = /^uma_[a-zA-Z0-9_-]{43}$/;
export const accountPublicOrigin = new URL(process.env.APP_PUBLIC_ORIGIN ?? "http://localhost:3000");
const loopbackHost = /^(127\.0\.0\.1|localhost|\[::1\])(?::\d+)?$/;

export function isLocalAccountAlias(hostHeader, protocol = accountPublicOrigin.protocol) {
  const host = hostHeader?.toLowerCase() ?? "";
  return (process.env.APP_ENV ?? "development") === "development" &&
    loopbackHost.test(accountPublicOrigin.host) && loopbackHost.test(host) &&
    (host !== accountPublicOrigin.host || protocol !== accountPublicOrigin.protocol);
}

export function cookieOptions(request, path, maxAge) {
  const local = loopbackHost.test(request.headers.get("host") ?? "");
  return { httpOnly: true, sameSite: "strict", secure: !local || accountAccess.startsWith("__Host-"), path, maxAge };
}

export function trustedOrigin(request) {
  try {
    const origin = new URL(request.headers.get("origin"));
    if (origin.origin !== request.headers.get("origin") || request.headers.get("sec-fetch-site") === "cross-site") return false;
    const configured = process.env.APP_PUBLIC_ORIGIN?.replace(/\/$/, "");
    if (configured) return origin.origin === configured;
    return (!process.env.APP_ENV || process.env.APP_ENV === "development") && origin.protocol === "http:"
      && /^(127\.0\.0\.1|localhost|\[::1\])$/.test(origin.hostname) && origin.host === request.headers.get("host");
  } catch { return false; }
}
