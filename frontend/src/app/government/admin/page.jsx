import { Database } from "lucide-react";
import { callReportsApi } from "../../reports/api";
import { AccountSignInLink, AccountSignOut } from "../../account/account-form";
import { ADMIN_ENDPOINT, readAdminToken } from "./api";
import { PdfUploadForm, PdfVisibility } from "./forms";
import CityIngestion from "./city-ingestion";
import AccountAdministration from "./account-administration";
import WorkspaceHeading from "../../workspace-heading";

export const metadata = { title: "Government PDF administration | UrbanMind AI" };

export default async function GovernmentAdminPage() {
  const token = await readAdminToken();
  const response = token && await callReportsApi(ADMIN_ENDPOINT, token);
  const documents = response?.ok ? await response.json().catch(() => null) : null;
  return (
    <main className="min-h-screen bg-[#f7f7f2] text-stone-950">
      <div className="mx-auto max-w-5xl px-5 py-8 sm:px-8">
        <WorkspaceHeading title="Data administration" description="Review city-source snapshots and maintain the government PDF index." icon={Database}>
          {Array.isArray(documents) && <AccountSignOut />}
        </WorkspaceHeading>
        {Array.isArray(documents) ? (
          <>
            <div className="grid items-start gap-4 xl:grid-cols-2"><PdfUploadForm /><CityIngestion /></div>
            <AccountAdministration />
            <h2 className="mt-8 text-xl font-semibold">Documents</h2>
            {documents.length === 0 && <p className="mt-2 text-sm">No PDFs have been added.</p>}
            <ul className="mt-3 divide-y divide-stone-200 rounded-xl border border-stone-300 bg-white">
              {documents.map((document) => (
                <li key={document.source_key} className="px-4 py-3">
                  <a href={document.source_url} className="font-semibold text-emerald-900 underline" target="_blank" rel="noreferrer">{document.title}</a>
                  <p className="mt-1 text-sm text-stone-700">{document.source_key} · {document.page_count} pages · {document.published ? "Searchable" : "Removed from search"}</p>
                  <PdfVisibility key={String(document.published)} document={document} />
                </li>
              ))}
            </ul>
          </>
        ) : <AccountSignInLink destination="/government/admin" />}
      </div>
    </main>
  );
}
