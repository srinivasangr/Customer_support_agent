"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { DemoAccounts, type DemoAccount } from "@/components/demo-accounts";
import { ConversationsView, CustomersView, OverviewView } from "@/components/desk-console";
import { api, ApiError } from "@/lib/api";
import type { Staff, TicketDetail, TicketSummary } from "@/lib/types";

type Filter = "open" | "in_progress" | "closed" | "all";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "open", label: "Open" },
  { value: "in_progress", label: "In progress" },
  { value: "closed", label: "Closed" },
  { value: "all", label: "All" },
];

const REFRESH_MS = 15_000;

type View = "tickets" | "conversations" | "customers" | "overview";

const VIEWS: { value: View; label: string; icon: string }[] = [
  { value: "tickets", label: "Tickets", icon: "confirmation_number" },
  { value: "conversations", label: "Conversations", icon: "forum" },
  { value: "customers", label: "Customers & limits", icon: "group" },
  { value: "overview", label: "Overview", icon: "monitoring" },
];

export function Desk() {
  const [staff, setStaff] = useState<Staff | null | undefined>(undefined);

  useEffect(() => {
    api<{ staff: Staff }>("/api/desk/me").then((r) => setStaff(r.staff), () => setStaff(null));
  }, []);

  if (staff === undefined) return <div className="min-h-screen bg-surface" />;
  if (staff === null) return <DeskSignIn onSignedIn={setStaff} />;
  return <DeskWorkspace staff={staff} onSignOut={() => setStaff(null)} />;
}

function DeskSignIn({ onSignedIn }: { onSignedIn: (staff: Staff) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    signIn(email, password);
  }

  function fill(account: DemoAccount) {
    setEmail(account.email);
    setPassword(account.password);
    setError(null);
  }

  async function signIn(email: string, password: string) {
    setError(null);
    try {
      const { staff } = await api<{ staff: Staff }>("/api/desk/login", { method: "POST", body: { email, password } });
      onSignedIn(staff);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-space-md bg-surface px-margin py-space-lg">
      <form onSubmit={onSubmit} className="flex w-full max-w-[380px] flex-col gap-space-md rounded-xl border border-outline-variant bg-surface-container-low p-space-lg">
        <div className="flex items-center gap-space-sm">
          <span className="material-symbols-outlined text-[24px] text-primary">support_agent</span>
          <h1 className="font-headline-sm text-on-surface">Support Desk</h1>
        </div>
        <p className="font-body-sm text-on-surface-variant">For Shopnest support staff.</p>
        <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Staff email"
          className="h-11 rounded-lg bg-surface-container px-3.5 font-body-md text-on-surface focus:outline-none focus:ring-2 focus:ring-primary-container" />
        <input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password"
          className="h-11 rounded-lg bg-surface-container px-3.5 font-body-md text-on-surface focus:outline-none focus:ring-2 focus:ring-primary-container" />
        {error && <p role="alert" className="font-body-sm text-error">{error}</p>}
        <button type="submit" className="h-11 rounded-lg bg-primary-container font-label-lg text-on-primary-fixed hover:bg-primary-fixed-dim">
          Sign in
        </button>
        <Link href="/" className="text-center font-body-sm text-primary hover:underline">Customer sign-in</Link>
      </form>
      <div className="w-full max-w-[380px]">
        <DemoAccounts kind="staff" onPick={fill} />
      </div>
    </main>
  );
}

function DeskWorkspace({ staff, onSignOut }: { staff: Staff; onSignOut: () => void }) {
  const [view, setView] = useState<View>("tickets");
  const [customerFilter, setCustomerFilter] = useState<{ id: string; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleError = useCallback(
    (err: unknown) => (err instanceof ApiError && err.status === 401 ? onSignOut() : setError((err as Error).message)),
    [onSignOut],
  );

  async function signOut() {
    await api("/api/desk/logout", { method: "POST" }).catch(() => undefined);
    onSignOut();
  }

  return (
    <div className="flex h-screen flex-col bg-surface">
      <header className="flex h-14 shrink-0 items-center justify-between gap-space-md border-b border-outline-variant bg-surface-container-low px-space-md">
        <div className="flex items-center gap-space-md">
          <span className="flex items-center gap-space-sm font-headline-sm text-on-surface">
            <span className="material-symbols-outlined text-primary">support_agent</span>Desk
          </span>
          <nav className="flex gap-space-xs">
            {VIEWS.map((v) => (
              <button
                key={v.value}
                type="button"
                onClick={() => {
                  setView(v.value);
                  setError(null);
                }}
                className={`flex items-center gap-1 rounded-lg px-space-sm py-1.5 font-label-md ${
                  view === v.value ? "bg-surface-container-high text-on-surface" : "text-on-surface-variant hover:text-on-surface"
                }`}
              >
                <span className="material-symbols-outlined text-[18px]">{v.icon}</span>
                {v.label}
              </button>
            ))}
          </nav>
        </div>
        <button type="button" onClick={signOut} className="font-label-md text-on-surface-variant hover:text-error">
          {staff.name} · {staff.role === "admin" ? "Admin" : "Support agent"} · Sign out
        </button>
      </header>
      {error && (
        <p role="alert" className="flex items-center justify-between bg-error-container px-space-md py-space-xs font-body-sm text-on-error-container">
          {error}
          <button type="button" onClick={() => setError(null)} className="material-symbols-outlined text-[18px]" aria-label="Dismiss">close</button>
        </p>
      )}
      <div className="min-h-0 flex-1 overflow-hidden">
        {view === "tickets" && <TicketsView onError={handleError} />}
        {view === "conversations" && (
          <ConversationsView staff={staff} customerFilter={customerFilter} onClearFilter={() => setCustomerFilter(null)} onError={handleError} />
        )}
        {view === "customers" && (
          <CustomersView
            staff={staff}
            onError={handleError}
            onViewChats={(customer) => {
              setCustomerFilter(customer);
              setView("conversations");
            }}
          />
        )}
        {view === "overview" && <OverviewView onError={handleError} />}
      </div>
    </div>
  );
}

function TicketsView({ onError }: { onError: (err: unknown) => void }) {
  const [filter, setFilter] = useState<Filter>("open");
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [selected, setSelected] = useState<TicketDetail | null>(null);

  const loadQueue = useCallback(async () => {
    const query = filter === "all" ? "" : `?status=${filter}`;
    const { tickets } = await api<{ tickets: TicketSummary[] }>(`/api/desk/tickets${query}`);
    setTickets(tickets);
  }, [filter]);

  const handleError = onError;

  useEffect(() => {
    loadQueue().catch(handleError);
    const timer = setInterval(() => loadQueue().catch(() => undefined), REFRESH_MS);
    return () => clearInterval(timer);
  }, [loadQueue, handleError]);

  async function open(id: string) {
    const { ticket } = await api<{ ticket: TicketDetail }>(`/api/desk/tickets/${id}`);
    setSelected(ticket);
  }

  async function act(path: string, body?: unknown) {
    if (!selected) return;
    try {
      const { ticket } = await api<{ ticket: TicketDetail }>(`/api/desk/tickets/${selected.id}/${path}`, {
        method: "POST",
        body,
      });
      setSelected(ticket);
      await loadQueue();
    } catch (err) {
      handleError(err);
    }
  }

  return (
    <div className="flex h-full">
      <aside className="flex w-[360px] shrink-0 flex-col border-r border-outline-variant bg-surface-container-low">
        <div className="flex gap-space-xs border-b border-outline-variant p-space-sm">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              onClick={() => setFilter(f.value)}
              className={`rounded-lg px-space-sm py-1 font-label-md ${
                filter === f.value ? "bg-surface-container-high text-on-surface" : "text-on-surface-variant hover:text-on-surface"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
        <div className="no-scrollbar flex-1 overflow-y-auto">
          {tickets.length === 0 && <p className="p-space-md font-body-sm text-on-surface-variant">No tickets here.</p>}
          {tickets.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => open(t.id).catch(handleError)}
              className={`flex w-full flex-col gap-1 border-b border-outline-variant p-space-md text-left hover:bg-surface-container-high ${
                selected?.id === t.id ? "bg-surface-container-high" : ""
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-mono-sm text-on-surface-variant">{t.id}</span>
                <span className={`rounded-full px-2 py-0.5 font-label-sm ${t.priority === "high" ? "bg-error/15 text-error" : "bg-surface-container-highest text-on-surface-variant"}`}>
                  {t.priority}
                </span>
              </div>
              <span className="font-label-lg text-on-surface">{t.customer_name} · {t.category}</span>
              <span className="line-clamp-2 font-body-sm text-on-surface-variant">{t.summary}</span>
              <span className="font-mono-sm text-on-surface-variant">
                {t.status.replace("_", " ")} · {t.assignee_name ?? "unassigned"} · {t.channel}
              </span>
            </button>
          ))}
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto p-margin">
        {selected ? <TicketView ticket={selected} onAct={act} /> : (
          <p className="font-body-md text-on-surface-variant">Pick a ticket to see the customer, the conversation and what happened so far.</p>
        )}
      </main>
    </div>
  );
}

function TicketView({ ticket, onAct }: { ticket: TicketDetail; onAct: (path: string, body?: unknown) => Promise<void> }) {
  const [text, setText] = useState("");

  async function submit(kind: "notes" | "replies") {
    if (!text.trim()) return;
    await onAct(kind, { body: text.trim() });
    setText("");
  }

  return (
    <div className="mx-auto flex max-w-[860px] flex-col gap-space-lg">
      <div className="flex flex-wrap items-start justify-between gap-space-md">
        <div>
          <p className="font-mono-sm text-on-surface-variant">{ticket.id} · {ticket.channel} · opened {ticket.created_at.slice(0, 10)}</p>
          <h1 className="font-headline-md text-on-surface">{ticket.customer_name}</h1>
          <p className="font-body-sm text-on-surface-variant">
            {ticket.customer_email} · {ticket.membership_tier} member{ticket.order_number ? ` · order ${ticket.order_number}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-space-sm">
          {!ticket.assignee_name && (
            <button type="button" onClick={() => onAct("assign")} className="h-9 rounded-lg bg-primary-container px-space-md font-label-lg text-on-primary-container">
              Pick up
            </button>
          )}
          <select
            value={ticket.status}
            onChange={(e) => onAct("status", { status: e.target.value })}
            className="h-9 rounded-lg border border-outline-variant bg-surface-container px-space-sm font-label-md text-on-surface"
          >
            <option value="open">Open</option>
            <option value="in_progress">In progress</option>
            <option value="closed">Closed</option>
          </select>
        </div>
      </div>

      <section className="rounded-xl border border-outline-variant bg-surface-container-low p-space-md">
        <h2 className="font-label-sm uppercase text-on-surface-variant">Summary from the assistant</h2>
        <p className="mt-space-xs font-body-md text-on-surface">{ticket.summary}</p>
      </section>

      {ticket.conversation.length > 0 && (
        <section className="flex flex-col gap-space-sm rounded-xl border border-outline-variant bg-surface-container-low p-space-md">
          <h2 className="font-label-sm uppercase text-on-surface-variant">Conversation</h2>
          {ticket.conversation.map((m) => (
            <p key={m.id} className="font-body-sm text-on-surface">
              <span className="font-label-md text-on-surface-variant">{m.role === "user" ? "Customer" : m.role === "staff" ? "Support" : "Assistant"}: </span>
              {m.content}
            </p>
          ))}
        </section>
      )}

      <section className="flex flex-col gap-space-sm rounded-xl border border-outline-variant bg-surface-container-low p-space-md">
        <h2 className="font-label-sm uppercase text-on-surface-variant">Activity</h2>
        {ticket.activity.map((a, i) => (
          <div key={i} className="flex gap-space-sm">
            <span className="w-36 shrink-0 font-mono-sm text-on-surface-variant">{a.created_at.slice(0, 16).replace("T", " ")}</span>
            <span className="font-body-sm text-on-surface">
              <span className="font-label-md">{a.kind}</span>
              {a.kind === "note" && <span className="text-on-surface-variant"> (private)</span>}: {a.body}
            </span>
          </div>
        ))}
      </section>

      <section className="flex flex-col gap-space-sm">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={4}
          placeholder="Write a reply to the customer, or a private note for the team"
          className="rounded-xl border border-outline-variant bg-surface-container-low p-space-md font-body-md text-on-surface focus:border-primary focus:outline-none"
        />
        <div className="flex justify-end gap-space-sm">
          <button type="button" onClick={() => submit("notes")} className="h-9 rounded-lg bg-surface-container-high px-space-md font-label-lg text-on-surface">
            Add private note
          </button>
          <button type="button" onClick={() => submit("replies")} className="h-9 rounded-lg bg-primary-container px-space-md font-label-lg text-on-primary-container">
            Reply to customer
          </button>
        </div>
      </section>
    </div>
  );
}
