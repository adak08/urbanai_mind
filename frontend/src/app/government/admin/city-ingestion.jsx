"use client";

import { useActionState, useState } from "react";
import { m } from "motion/react";
import { FileStack } from "lucide-react";
import { updateIngestion } from "./city-ingestion-actions";

const operations = { sources: "List sources", register: "Register a source", upload: "Stage a file", snapshots: "List snapshots",
  refresh: "Check a scheduled source", preview: "Preview a snapshot", review: "Approve and publish", reject: "Reject a staged snapshot" };
const fieldClass = "w-full rounded border border-stone-300 bg-white p-2";

function IngestionResult({ data }) {
  if (Array.isArray(data)) {
    return data.length ? <ul className="max-h-72 divide-y divide-stone-200 overflow-auto text-sm">
      {data.map((item) => <li key={item.id ?? item.source_key} className="py-2">
        <strong>{item.title ?? item.format?.toUpperCase() ?? "Snapshot"}</strong>
        <code className="block break-all text-xs text-stone-700">{item.id ?? item.source_key}</code>
        <small className="text-stone-700">{[item.category, item.last_status ?? (item.reviewed_at ? "Reviewed" : null), item.retrieved_at].filter(Boolean).join(" · ")}</small>
      </li>)}
    </ul> : <p className="text-sm text-stone-600">No entries in this scope.</p>;
  }
  const rows = data.rows;
  return <>
    {Array.isArray(rows) && <p className="text-sm text-stone-700">{data.row_count} extracted rows · {data.columns.length} columns
      {data.assistance !== "not_requested" && ` · Mapping ${data.assistance.replaceAll("_", " ")}`}</p>}
    {data.snapshot_id && <code className="block break-all text-xs">{data.snapshot_id}</code>}
    {data.status && <p className="text-sm capitalize">{data.status}</p>}
    {data.staged != null && <p className="text-sm">{data.staged} staged · {data.unchanged} unchanged · {data.failed} failed</p>}
    <details className="mt-2 text-xs">
      <summary className="font-semibold text-emerald-900">View response details</summary>
      <pre className="mt-2 max-h-72 overflow-auto rounded-md bg-stone-100 p-3">{JSON.stringify(data, null, 2)}</pre>
    </details>
  </>;
}

export default function CityIngestion() {
  const [operation, setOperation] = useState("sources");
  const [snapshot, setSnapshot] = useState("");
  const [mapping, setMapping] = useState("");
  const [result, submit, pending] = useActionState(updateIngestion, {});
  const source = ["register", "upload", "snapshots", "refresh"].includes(operation);
  return <details className="rounded-xl border border-stone-300 bg-white p-5">
    <summary className="cursor-pointer font-semibold"><FileStack size={16} className="mx-2 inline text-primary" />City data ingestion</summary>
    <form action={submit} className="mt-3 space-y-3 text-sm">
      <label className="block">Action <select name="operation" className={fieldClass} value={operation} onChange={(event) => setOperation(event.target.value)}>
        {Object.entries(operations).map(([name, label]) => <option value={name} key={name}>{label}</option>)}
      </select></label>
      {source && <label className="block">Source key <input className={fieldClass} name="source" required /></label>}
      {operation === "register" && <>
        <label className="block">Category <select className={fieldClass} name="category">
          {["demographics", "roads", "footpaths", "drainage", "water_quality", "projects"].map((value) => <option key={value}>{value}</option>)}
        </select></label>
        {Object.entries({ title: "Title", publisher: "Publisher", source_url: "Public HTTPS source URL", rights: "Reuse rights", coverage: "Coverage and limitations" }).map(([key, label]) =>
          <label key={key} className="block">{label} <input className={fieldClass} name={key} required /></label>)}
        <label className="block">Observation date, if known <input type="date" className={fieldClass} name="observed_on" /></label>
        <label className="block">Freshness window in days <input type="number" className={fieldClass} name="refresh_days" min="0" max="3650" defaultValue="0" /></label>
        <p>Use zero for historical data. Manually registered sources are refreshed by upload.</p>
      </>}
      {operation === "upload" && <>
        <label className="block">File format <select className={fieldClass} name="format">{["csv", "xlsx", "json", "pdf"].map((value) => <option key={value}>{value}</option>)}</select></label>
        <label className="block">Snapshot file <input className={fieldClass} required name="file" type="file" accept=".csv,.xlsx,.json,.geojson,.pdf" /></label>
        <label className="block">Extraction settings <textarea className={fieldClass} name="options" defaultValue="{}" /></label>
        <p>For Excel use a sheet name and header row if needed. For PDF tables provide page numbers, for example {`{"pages":[3],"ocr":true}`}.</p>
      </>}
      {["preview", "review", "reject"].includes(operation) && <label className="block">Snapshot ID <input className={fieldClass} name="snapshot" value={snapshot} onChange={(event) => setSnapshot(event.target.value)} required /></label>}
      {operation === "reject" && <label className="block">Reason <input className={fieldClass} name="note" required /></label>}
      {operation === "preview" && <label className="block"><input name="assist" type="checkbox" /> Request a Gemini mapping suggestion using column names</label>}
      {operation === "review" && <>
        <label className="block">Reviewed mapping JSON <textarea className={fieldClass} name="mapping" value={mapping} onChange={(event) => setMapping(event.target.value)} required placeholder={'{"external_id":"ID","label":"Name"}'} /></label>
        <label className="block">Review note <input className={fieldClass} name="note" required /></label>
        <label className="block"><input name="approved" type="checkbox" required /> I reviewed the source, mapping, values and geography for publication.</label>
      </>}
      <button type="submit" disabled={pending} className="ui-button ui-button-primary">{pending ? "Working…" : operations[operation]}</button>
    </form>
    {result.error && <p role="alert" className="mt-3 text-sm">{result.error}</p>}
    {result.data && <m.div key={JSON.stringify(result.data).slice(0, 100)} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} className="mt-4">
      <p role="status" className="text-sm font-semibold">Ingestion result</p>
      <IngestionResult data={result.data} />
    </m.div>}
    {operation === "preview" && result.snapshot && <button type="button" className="mt-3 text-sm font-medium underline" onClick={() => {
      setSnapshot(result.snapshot);
      setMapping(result.data.suggestion ? JSON.stringify(result.data.suggestion, null, 2) : "");
      setOperation("review");
    }}>Open mapping for review</button>}
  </details>;
}
