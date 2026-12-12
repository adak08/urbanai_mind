import Link from "next/link";
import { loadGovernmentDocuments } from "./api";
import DocumentSearch from "./document-search";

export const metadata = { title: "Chandigarh government documents | UrbanMind AI" };

export default async function GovernmentDocuments() {
  const documents = await loadGovernmentDocuments();
  return (
    <main className="min-h-screen bg-[#f7f7f2] text-stone-950">
      <div className="mx-auto max-w-3xl px-5 py-8 sm:px-8">
        <Link href="/" className="text-sm font-semibold text-emerald-900 underline">UrbanMind AI</Link>
        <Link href="/copilot" className="ml-4 text-sm font-semibold text-emerald-900 underline">City Copilot</Link>
        <Link href="/government/admin" className="ml-4 text-sm font-semibold text-emerald-900 underline">Manage PDFs</Link>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight">Chandigarh government documents</h1>
        <p className="mt-2 text-sm text-stone-700">Search the indexed government sources and open the original PDF page for context.</p>
        <DocumentSearch documents={documents ?? []} />
        <section className="mt-9" aria-labelledby="indexed-pdfs">
          <h2 id="indexed-pdfs" className="text-xl font-semibold">Indexed PDFs{documents && ` (${documents.length})`}</h2>
          {documents === null && <p className="mt-2 text-sm text-stone-700">The document list is temporarily unavailable.</p>}
          {documents?.length === 0 && <p className="mt-2 text-sm text-stone-700">No PDFs are indexed yet.</p>}
          {documents?.length > 0 && (
            <ul className="mt-3 divide-y divide-stone-200 rounded-xl border border-stone-300 bg-white">
              {documents.map((document) => (
                <li key={document.source_key} className="px-4 py-3">
                  <a href={document.url} target="_blank" rel="noreferrer" className="font-semibold text-emerald-900 underline">{document.title}</a>
                  <p className="mt-1 text-sm text-stone-700">
                    {document.publisher} · {document.indexed_pages} of {document.page_count} pages indexed
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
