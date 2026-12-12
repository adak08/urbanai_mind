import { NextResponse } from "next/server";
import { randomBytes } from "node:crypto";

export function proxy(request) {
  const production = ["staging", "production"].includes(process.env.APP_ENV);
  const nonce = randomBytes(18).toString("base64");
  const policy = [
    "default-src 'self'",
    production ? `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'` : "script-src 'self' 'unsafe-inline' 'unsafe-eval'",
    "style-src 'self' 'unsafe-inline'", "font-src 'self'", "img-src 'self' data: blob:",
    "worker-src 'self' blob:", "connect-src 'self' https://tiles.openfreemap.org",
    "base-uri 'self'", "form-action 'self'", "object-src 'none'", "frame-ancestors 'none'",
  ].join("; ");
  const forwarded = new Headers(request.headers);
  forwarded.set("x-nonce", nonce);
  forwarded.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers: forwarded } });
  response.headers.set("Content-Security-Policy", policy);
  if (production) response.headers.set("Strict-Transport-Security", "max-age=31536000");
  return response;
}

export const config = { matcher: ["/((?!api|_next|maplibre-worker.mjs|.*\\.[a-zA-Z0-9]+$).*)"] };
