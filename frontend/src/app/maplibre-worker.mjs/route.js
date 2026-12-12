import { readFile } from "node:fs/promises";
import { join } from "node:path";

export const dynamic = "force-static";

export async function GET() {
  const worker = join(process.cwd(), "node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs");
  return new Response(await readFile(worker, "utf8"), {
    headers: { "Content-Type": "text/javascript; charset=utf-8" },
  });
}
