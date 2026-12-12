"use client";

import { useState } from "react";
import { send } from "../../account/account-form";

const input = "mt-1 block w-full rounded-md border border-stone-400 bg-card px-3 py-2";
const action = "ui-button ui-button-secondary";

export default function AccountAdministration() {
  const [accounts, setAccounts] = useState(null);
  const [events, setEvents] = useState(null);
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  async function handle(operation) {
    try { await operation(); }
    catch (error) { setStatus(error.message); }
  }
  async function list(at) {
    setAccounts(await send(`admin/accounts?offset=${at}`, "GET"));
    setOffset(at);
  }
  return <details className="urban-map-panel mt-4">
    <summary className="font-semibold">Account administration</summary>
    <form className="mt-4 space-y-3" onSubmit={(event) => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(event.currentTarget));
      void handle(async () => {
        const value = await send("admin/invite", "POST", { ...data, existing_account_id: data.existing_account_id || null });
        setStatus(value.message);
      });
    }}>
      <h2 className="font-semibold">Invite an account</h2>
      <label className="block text-sm">Verified recipient email<input name="email" type="email" required className={input} /></label>
      <label className="block text-sm">Display name<input name="name" maxLength={100} required className={input} /></label>
      <label className="block text-sm">Requested role<select className={input} name="role"><option value="official">Official</option><option value="citizen">Citizen</option></select></label>
      <label className="block text-sm">Existing reporting account ID, if migrating<input name="existing_account_id" className={input} maxLength={36} /></label>
      <button className="ui-button ui-button-primary">Approve and queue invitation</button>
    </form>
    <div className="my-4 flex flex-wrap gap-2">
      <button type="button" className={action} onClick={() => void handle(() => list(0))}>List accounts</button>
      <button type="button" className={action} onClick={() => void handle(async () => setEvents(await send("admin/audit", "GET")))}>Show permission audit</button>
    </div>
    {accounts && <section aria-label="Accounts">
      <ul className="divide-y divide-stone-200">{accounts.map((account) => <li className="py-3 text-sm" key={account.id}>
        <strong>{account.display_name}</strong><p>{account.email} · {account.role} · {account.suspended_at ? "Suspended" : account.verified_at ? "Verified" : "Invited"}</p>
        <code className="break-all text-xs">{account.id}</code>
        {account.role !== "admin" && <div className="mt-2 flex flex-wrap gap-2">
          <button type="button" className={action} onClick={() => void handle(async () => {
            if (!confirm(account.suspended_at ? "Restore this account?" : "Suspend this account and revoke its sessions?")) return;
            await send(`admin/accounts/${account.id}`, "PATCH", { suspended: !account.suspended_at }); await list(offset);
          })}>{account.suspended_at ? "Restore" : "Suspend"}</button>
          {account.verified_at && !account.suspended_at && <button type="button" className={action} onClick={() => void handle(async () => {
            const role = account.role === "official" ? "citizen" : "official";
            if (!confirm(`Change this account to ${role} and revoke all its sessions?`)) return;
            await send(`admin/accounts/${account.id}/role`, "PATCH", { role, approved: true }); await list(offset);
          })}>{account.role === "official" ? "Change to citizen" : "Approve as official"}</button>}
        </div>}
      </li>)}</ul>
      {offset > 0 && <button type="button" className={action} onClick={() => void handle(() => list(offset - 30))}>Previous accounts</button>}
      {accounts.length === 30 && <button type="button" className={action} onClick={() => void handle(() => list(offset + 30))}>Next accounts</button>}
    </section>}
    {events && <section className="mt-3" aria-label="Permission audit"><ul className="space-y-1 text-sm">
      {events.map((event) => <li key={event.id}><strong>{event.action.replaceAll("_", " ")}</strong> · {new Date(event.occurred_at).toLocaleString()}
        {event.target_id && <code className="ml-2 break-all text-xs">{event.target_id}</code>}</li>)}
    </ul></section>}
    {status && <p className="mt-3 text-sm" role="status">{status}</p>}
  </details>;
}
