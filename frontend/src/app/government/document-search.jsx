"use client";

import { useActionState } from "react";
import { askGovernment } from "./actions";

export default function DocumentSearch({ documents }) {
  const [state, ask, pending] = useActionState(askGovernment, null);
  const result = state?.result;
  return (
    <>
      <form action={ask} className="mt-6">
        <label htmlFor="government-question" className="block text-sm font-semibold">Question about the indexed documents</label>
        <input key={state?.question ?? ""} id="government-question" name="question" type="search" required minLength={3} maxLength={300}
          placeholder="What does the budget say about new buses?" defaultValue={state?.question ?? ""}
          className="mt-2 w-full rounded-lg border border-stone-400 bg-white px-3 py-2" />
        {documents.length > 1 && (
          <label className="mt-3 block text-sm font-semibold">
            Search within
            <select key={state?.sourceKey ?? ""} name="sourceKey" defaultValue={state?.sourceKey ?? ""}
              className="mt-2 block w-full rounded-lg border border-stone-400 bg-white px-3 py-2 font-normal">
              <option value="">All indexed PDFs</option>
              {documents.map((document) => <option key={document.source_key} value={document.source_key}>{document.title}</option>)}
            </select>
          </label>
        )}
        <button type="submit" disabled={pending} className="mt-3 rounded-lg bg-emerald-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">
          {pending ? "Searching…" : "Search documents"}
        </button>
      </form>
      {state?.error && <p className="mt-5 text-sm text-red-800" role="alert">{state.error}</p>}
      {result && (
        <section className="mt-6 rounded-xl border border-stone-300 bg-white p-5" aria-live="polite" aria-label="Document search result">
          {result.status === "evidence_found" ? (
            <>
              <h2 className="text-lg font-semibold">Source passage</h2>
              <blockquote className="mt-2 border-l-2 border-emerald-300 pl-3">{result.answer}</blockquote>
              {result.citations.map((source) => (
                <div key={source.url} className="mt-4 text-sm">
                  <a href={source.url} target="_blank" rel="noreferrer" className="font-semibold text-emerald-900 underline">
                    {source.title} · PDF page {source.page}
                  </a>
                  <p className="mt-1 text-stone-700">
                    {source.publisher} · {source.version}{source.published_on ? ` · ${source.published_on}` : ""}
                  </p>
                </div>
              ))}
            </>
          ) : <p>{result.answer}</p>}
        </section>
      )}
    </>
  );
}
