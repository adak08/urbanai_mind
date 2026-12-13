import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { parseEnv } from "node:util";

const defaults = {
  APP_ENV: "development",
  APP_PUBLIC_ORIGIN: "http://127.0.0.1:3000",
  API_BASE_URL: "http://127.0.0.1:8000",
};
let root = {};
try {
  root = parseEnv(readFileSync(new URL("../../.env", import.meta.url), "utf8").replace(/^\uFEFF/, ""));
} catch (error) {
  if (error.code !== "ENOENT") throw new Error("Cannot read the root .env.");
}

// Set only server routing settings before Next.js loads its project dotenv files.
for (const [name, fallback] of Object.entries(defaults)) {
  process.env[name] = (process.env[name] ?? root[name] ?? fallback).trim();
  if (!process.env[name]) throw new Error(`Set ${name} before starting Next.js.`);
}
if (!["development", "staging", "production"].includes(process.env.APP_ENV)) {
  throw new Error("Invalid APP_ENV.");
}
for (const name of ["APP_PUBLIC_ORIGIN", "API_BASE_URL"]) {
  let url;
  try {
    url = new URL(process.env[name]);
  } catch {
    throw new Error(`Invalid ${name}.`);
  }
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password ||
      url.pathname !== "/" || url.search || url.hash ||
      (name === "APP_PUBLIC_ORIGIN" && process.env.APP_ENV !== "development" && url.protocol !== "https:")) {
    throw new Error(`Invalid ${name}.`);
  }
}

const require = createRequire(import.meta.url);
process.argv[1] = require.resolve("next/dist/bin/next");
await import(pathToFileURL(process.argv[1]).href);
