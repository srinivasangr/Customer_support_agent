"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export type DemoAccount = { name: string; email: string; password: string };

/**
 * The seeded demo logins, served by the backend from its seed file (GET /api/auth/demo-accounts).
 * Clicking one fills the sign-in form; it does not sign in. Hidden when the backend has SHOW_DEMO_ACCOUNTS=false.
 */
export function DemoAccounts({ kind, onPick }: { kind: "customer" | "staff"; onPick: (account: DemoAccount) => void }) {
  const [accounts, setAccounts] = useState<DemoAccount[]>([]);

  useEffect(() => {
    api<{ accounts: DemoAccount[] }>(`/api/auth/demo-accounts?kind=${kind}`).then((r) => setAccounts(r.accounts), () => undefined);
  }, [kind]);

  if (accounts.length === 0) return null;
  return (
    <section className="rounded-xl border border-outline-variant bg-surface-container-low p-space-md">
      <h2 className="font-label-sm uppercase text-on-surface-variant">Demo accounts</h2>
      <p className="mb-space-sm mt-1 font-body-sm text-on-surface-variant">Click one to fill in the form.</p>
      <div className="flex flex-col">
        {accounts.map((account) => (
          <button
            key={account.email}
            type="button"
            onClick={() => onPick(account)}
            className="flex items-center justify-between gap-space-sm rounded-lg px-space-sm py-1.5 text-left hover:bg-surface-container-high"
          >
            <span className="font-label-lg text-on-surface">{account.name}</span>
            <span className="truncate font-mono-sm text-on-surface-variant">{account.email}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
