"use client";

import { useActionState } from "react";
import { changeVisibility, signInAdmin, uploadPdf } from "./actions";

const input = "mt-1 block w-full rounded-md border border-stone-400 bg-white px-3 py-2";
const button = "rounded-md bg-emerald-900 px-3 py-2 text-sm font-semibold text-white disabled:opacity-60";

function FormStatus({ state }) {
  if (state?.error) return <p role="alert" className="text-sm text-red-800">{state.error}</p>;
  if (state?.message) return <p role="status" className="text-sm text-emerald-900">{state.message}</p>;
  return null;
}

export function AdminSignIn() {
  const [state, action, pending] = useActionState(signInAdmin, null);
  return (
    <form action={action} className="mt-4 max-w-md space-y-3 rounded-xl border border-stone-300 bg-white p-5">
      <label className="block text-sm font-medium">
        Administrator access token
        <input autoComplete="off" name="token" type="password" required maxLength={1024} className={input} />
      </label>
      <FormStatus state={state} />
      <button type="submit" disabled={pending} className={button}>{pending ? "Signing in…" : "Sign in"}</button>
    </form>
  );
}

export function PdfUploadForm() {
  const [state, action, pending] = useActionState(uploadPdf, null);
  return (
    <form action={action} className="rounded-xl border border-stone-300 bg-white p-5">
      <fieldset disabled={pending} className="space-y-3">
        <legend className="font-semibold">Add a government PDF</legend>
        <p className="text-sm text-stone-700">
          Upload a text-searchable PDF up to 4 MiB. Reuse a document key only to publish a new version of that source.
        </p>
        <label className="block text-sm">PDF file<input className={input} name="pdf" type="file" accept="application/pdf,.pdf" required /></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm">Document key<input className={input} name="source_key" required maxLength={100} pattern="[a-z0-9][a-z0-9\-]{0,99}" placeholder="transport-plan" /></label>
          <label className="block text-sm">Title<input className={input} name="title" required maxLength={250} /></label>
          <label className="block text-sm">Publisher<input className={input} name="publisher" required maxLength={250} /></label>
          <label className="block text-sm">Version<input className={input} name="source_version" required maxLength={250} /></label>
          <label className="block text-sm">Publication date<input className={input} name="published_on" type="date" /></label>
          <label className="block text-sm">Financial year (optional)<input className={input} name="financial_year" placeholder="2026-27" pattern="[0-9]{4}-[0-9]{2}" /></label>
        </div>
        <label className="block text-sm">Official PDF link<input className={input} name="source_url" type="url" required maxLength={1500} /></label>
        <label className="flex items-start gap-2 text-sm"><input className="mt-1" name="ocr" type="checkbox" /> Use English OCR on scanned pages</label>
        <label className="flex items-start gap-2 text-sm">
          <input className="mt-1" name="reviewed" type="checkbox" required />
          I verified this PDF against the official source and reviewed it for public search.
        </label>
        <FormStatus state={state} />
        <button type="submit" className={button}>{pending ? "Indexing…" : "Add to search"}</button>
      </fieldset>
    </form>
  );
}

export function PdfVisibility({ document }) {
  const [state, action, pending] = useActionState(changeVisibility, null);
  return (
    <form action={action} className="mt-2 space-y-2">
      <input type="hidden" name="source_key" value={document.source_key} />
      <input type="hidden" name="action" value={document.published ? "withdraw" : "restore"} />
      {document.published && (
        <label className="flex items-center gap-2 text-sm">
          <input name="confirmed" type="checkbox" required />
          Confirm removal from public search
        </label>
      )}
      <button type="submit" disabled={pending} className="rounded-md border border-stone-400 px-3 py-1.5 text-sm font-medium disabled:opacity-60">
        {pending ? "Saving…" : document.published ? "Remove from search" : "Restore to search"}
      </button>
      <FormStatus state={state} />
    </form>
  );
}
