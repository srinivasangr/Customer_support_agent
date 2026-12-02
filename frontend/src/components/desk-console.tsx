"use client";

/**
 * The Desk console: every conversation, every customer's usage, and the controls on them.
 * All staff can read and message customers. Admins can also change limits, pause chat, unlock sign-in
 * and delete conversations. The backend enforces the same rules; the UI only hides what can't be used.
 */
import { useCallback, useEffect, useState } from "react";
import { api, costLabel } from "@/lib/api";
import type { AuditEntry, ConversationDetail, ConversationSummary, CustomerRow, Metrics, Staff } from "@/lib/types";

const REFRESH_MS = 10_000;

type OnError = (err: unknown) => void;

function when(iso: string): string {
  return iso.slice(0, 16).replace("T", " ");
}

function thousands(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

// ---------- Conversations ----------

export function ConversationsView({
  staff,
  customerFilter,
  onClearFilter,
  onError,
}: {
  staff: Staff;
  customerFilter: { id: string; name: string } | null;
  onClearFilter: () => void;
  onError: OnError;
}) {
  const [query, setQuery] = useState("");
  const [list, setList] = useState<ConversationSummary[]>([]);
  const [open, setOpen] = useState<ConversationDetail | null>(null);
  const [reply, setReply] = useState("");

  const load = useCallback(async () => {
    const params = new URLSearchParams({ q: query });
    if (customerFilter) params.set("customer_id", customerFilter.id);
    const { conversations } = await api<{ conversations: ConversationSummary[] }>(`/api/desk/conversations?${params}`);
    setList(conversations);
  }, [query, customerFilter]);

  const show = useCallback(async (id: string) => {
    const { conversation } = await api<{ conversation: ConversationDetail }>(`/api/desk/conversations/${id}`);
    setOpen(conversation);
  }, []);

  useEffect(() => {
    load().catch(onError);
    const timer = setInterval(() => {
      load().catch(() => undefined);
      if (open) show(open.id).catch(() => undefined);
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load, show, open, onError]);

  async function send() {
    if (!open || !reply.trim()) return;
    try {
      const { conversation } = await api<{ conversation: ConversationDetail }>(
        `/api/desk/conversations/${open.id}/messages`,
        { method: "POST", body: { body: reply.trim() } },
      );
      setOpen(conversation);
      setReply("");
    } catch (err) {
      onError(err);
    }
  }

  async function remove() {
    if (!open) return;
    // The confirmation lives in the UI on purpose: deleting cannot be undone.
    if (!window.confirm(`Delete "${open.title}" for ${open.customer_name}? Messages, traces and the agent's memory of it are removed. This cannot be undone.`)) return;
    try {
      await api(`/api/desk/conversations/${open.id}`, { method: "DELETE" });
      setOpen(null);
      await load();
    } catch (err) {
      onError(err);
    }
  }

  const turns = Object.fromEntries((open?.turns ?? []).map((t) => [t.turn_no, t]));

  return (
    <div className="flex h-full min-h-0">
      <aside className="flex w-[380px] shrink-0 flex-col border-r border-outline-variant bg-surface-container-low">
        <div className="flex flex-col gap-space-xs border-b border-outline-variant p-space-sm">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by customer, email or title"
            className="h-9 rounded-lg bg-surface-container px-3 font-body-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary-container"
          />
          {customerFilter && (
            <button type="button" onClick={onClearFilter} className="self-start rounded-full bg-primary-container px-2 py-0.5 font-label-md text-on-primary-container">
              {customerFilter.name} ✕
            </button>
          )}
        </div>
        <div className="no-scrollbar flex-1 overflow-y-auto">
          {list.length === 0 && <p className="p-space-md font-body-sm text-on-surface-variant">No conversations.</p>}
          {list.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => show(c.id).catch(onError)}
              className={`flex w-full flex-col gap-1 border-b border-outline-variant p-space-md text-left hover:bg-surface-container-high ${
                open?.id === c.id ? "bg-surface-container-high" : ""
              }`}
            >
              <div className="flex items-center justify-between gap-space-sm">
                <span className="truncate font-label-lg text-on-surface">{c.customer_name}</span>
                <span className="shrink-0 font-mono-sm text-on-surface-variant">{when(c.updated_at)}</span>
              </div>
              <span className="truncate font-body-sm text-on-surface-variant">{c.title}</span>
              <span className="flex flex-wrap gap-space-sm font-mono-sm text-on-surface-variant">
                <span>{c.customer_messages} msgs</span>
                {c.voice_messages > 0 && <span>· voice</span>}
                <span>· {thousands(c.tokens)} tokens</span>
                <span>· {costLabel(c.cost_micros)}</span>
                {c.failed_turns > 0 && <span className="text-error">· {c.failed_turns} failed</span>}
                {c.open_ticket && <span className="text-tertiary">· {c.open_ticket}</span>}
              </span>
            </button>
          ))}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        {!open ? (
          <p className="p-margin font-body-md text-on-surface-variant">
            Pick a conversation to read it, see what each answer cost, and write to the customer.
          </p>
        ) : (
          <>
            <div className="flex items-start justify-between gap-space-md border-b border-outline-variant p-space-md">
              <div className="min-w-0">
                <h2 className="truncate font-headline-sm text-on-surface">{open.title}</h2>
                <p className="font-body-sm text-on-surface-variant">
                  {open.customer_name} · {open.customer_email} · {open.membership_tier} member · started {when(open.created_at)}
                </p>
              </div>
              {staff.role === "admin" && (
                <button type="button" onClick={remove} className="flex h-9 shrink-0 items-center gap-1 rounded-lg bg-error-container px-space-md font-label-lg text-on-error-container">
                  <span className="material-symbols-outlined text-[18px]">delete</span>Delete
                </button>
              )}
            </div>

            <div className="flex-1 overflow-y-auto p-space-md">
              <div className="mx-auto flex max-w-[820px] flex-col gap-space-sm">
                {open.messages.map((m) => (
                  <div key={m.id} className={`flex flex-col gap-1 rounded-xl p-space-sm ${
                    m.role === "user" ? "self-end bg-surface-container-high" : m.role === "staff" ? "border border-tertiary bg-surface-container-low" : "bg-surface-container-low"
                  } max-w-[85%]`}>
                    <span className="flex items-center gap-1 font-label-md text-on-surface-variant">
                      {m.role === "user" ? "Customer" : m.role === "staff" ? "Support" : "Assistant"}
                      {m.modality === "voice" && <span className="material-symbols-outlined text-[14px]">mic</span>}
                      <span className="font-mono-sm">· {when(m.created_at)}</span>
                      {m.role === "assistant" && turns[m.turn_no] && (
                        <span className="font-mono-sm">
                          · {thousands(turns[m.turn_no].tokens_in + turns[m.turn_no].tokens_out)} tokens · {costLabel(turns[m.turn_no].cost_micros)}
                          {turns[m.turn_no].status === "failed" && <span className="text-error"> · failed</span>}
                        </span>
                      )}
                    </span>
                    <p className="whitespace-pre-wrap font-body-sm text-on-surface">{m.content}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex gap-space-sm border-t border-outline-variant p-space-sm">
              <textarea
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                rows={2}
                placeholder={`Write to ${open.customer_name}. It appears in their chat, and the assistant sees it too.`}
                className="flex-1 rounded-lg border border-outline-variant bg-surface-container-low p-space-sm font-body-sm text-on-surface focus:border-primary focus:outline-none"
              />
              <button type="button" onClick={send} className="h-10 self-end rounded-lg bg-primary-container px-space-md font-label-lg text-on-primary-container">
                Send
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}

// ---------- Customers ----------

export function CustomersView({
  staff,
  onViewChats,
  onError,
}: {
  staff: Staff;
  onViewChats: (customer: { id: string; name: string }) => void;
  onError: OnError;
}) {
  const [rows, setRows] = useState<CustomerRow[]>([]);
  const isAdmin = staff.role === "admin";

  const load = useCallback(async () => {
    const { customers } = await api<{ customers: CustomerRow[] }>("/api/desk/customers");
    setRows(customers);
  }, []);

  useEffect(() => {
    load().catch(onError);
    const timer = setInterval(() => load().catch(() => undefined), REFRESH_MS);
    return () => clearInterval(timer);
  }, [load, onError]);

  async function act(path: string, method: "POST" | "PUT", body?: unknown) {
    try {
      await api(`/api/desk/customers/${path}`, { method, body });
      await load();
    } catch (err) {
      onError(err);
    }
  }

  function setLimit(row: CustomerRow) {
    const answer = window.prompt(
      `Daily token limit for ${row.name} (empty = default). One answer usually uses 3,000-8,000 tokens.`,
      String(row.usage.token_limit),
    );
    if (answer === null) return;
    const value = answer.trim() === "" ? null : Number(answer.replace(/[,_\s]/g, ""));
    if (value !== null && (!Number.isInteger(value) || value < 1000)) {
      onError(new Error("Enter a whole number of at least 1,000 tokens, or leave it empty for the default."));
      return;
    }
    act(`${row.id}/token-limit`, "PUT", { tokens_per_day: value });
  }

  return (
    <div className="overflow-auto p-margin">
      {!isAdmin && (
        <p className="mb-space-md font-body-sm text-on-surface-variant">
          You can see usage. Changing limits, pausing chat and unlocking sign-in need a Desk admin.
        </p>
      )}
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="border-b border-outline-variant font-label-sm uppercase text-on-surface-variant">
            <th className="p-space-sm">Customer</th>
            <th className="p-space-sm">Tokens today</th>
            <th className="p-space-sm">Messages today</th>
            <th className="p-space-sm">Status</th>
            <th className="p-space-sm">Actions</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const share = Math.min(1, row.usage.tokens_used / row.usage.token_limit);
            const locked = row.locked_until !== null;
            return (
              <tr key={row.id} className="border-b border-outline-variant align-top">
                <td className="p-space-sm">
                  <p className="font-label-lg text-on-surface">{row.name}</p>
                  <p className="font-mono-sm text-on-surface-variant">
                    {row.email} · {row.membership_tier} · {row.chats} chats
                  </p>
                </td>
                <td className="w-56 p-space-sm">
                  <p className="font-mono-sm text-on-surface">
                    {thousands(row.usage.tokens_used)} / {thousands(row.usage.token_limit)}
                  </p>
                  <div className="mt-1 h-1.5 rounded-full bg-surface-container-highest">
                    <div className={`h-1.5 rounded-full ${share >= 1 ? "bg-error" : "bg-primary"}`} style={{ width: `${share * 100}%` }} />
                  </div>
                </td>
                <td className="p-space-sm font-mono-sm text-on-surface">
                  {row.usage.messages_used} / {row.usage.message_limit}
                </td>
                <td className="p-space-sm font-body-sm">
                  {row.usage.blocked && <span className="mr-1 rounded-full bg-error-container px-2 py-0.5 text-on-error-container">chat paused</span>}
                  {locked && <span className="mr-1 rounded-full bg-error-container px-2 py-0.5 text-on-error-container">sign-in locked</span>}
                  {share >= 1 && <span className="rounded-full bg-surface-container-highest px-2 py-0.5 text-on-surface">limit reached</span>}
                  {!row.usage.blocked && !locked && share < 1 && <span className="text-on-surface-variant">active</span>}
                </td>
                <td className="p-space-sm">
                  <div className="flex flex-wrap gap-1">
                    <SmallButton onClick={() => onViewChats({ id: row.id, name: row.name })}>Chats</SmallButton>
                    {isAdmin && (
                      <>
                        <SmallButton onClick={() => setLimit(row)}>Set limit</SmallButton>
                        <SmallButton onClick={() => act(`${row.id}/reset-usage`, "POST")}>Reset usage</SmallButton>
                        <SmallButton onClick={() => act(`${row.id}/block`, "POST", { blocked: !row.usage.blocked })}>
                          {row.usage.blocked ? "Resume chat" : "Pause chat"}
                        </SmallButton>
                        {locked && <SmallButton onClick={() => act(`${row.id}/unlock`, "POST")}>Unlock sign-in</SmallButton>}
                      </>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function SmallButton({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} className="rounded-lg bg-surface-container-high px-2 py-1 font-label-md text-on-surface hover:bg-surface-container-highest">
      {children}
    </button>
  );
}

// ---------- Overview ----------

export function OverviewView({ onError }: { onError: OnError }) {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);

  const load = useCallback(async () => {
    const r = await api<{ metrics: Metrics; audit: AuditEntry[] }>("/api/desk/overview");
    setMetrics(r.metrics);
    setAudit(r.audit);
  }, []);

  useEffect(() => {
    load().catch(onError);
    const timer = setInterval(() => load().catch(() => undefined), REFRESH_MS);
    return () => clearInterval(timer);
  }, [load, onError]);

  if (!metrics) return <p className="p-margin font-body-sm text-on-surface-variant">Loading…</p>;
  const stats: [string, string][] = [
    ["Answers", String(metrics.turns)],
    ["Escalated to a person", String(metrics.escalated)],
    ["Failed (handed to support)", String(metrics.failed)],
    ["Latency p50 / p95", `${((metrics.latency_ms.p50 ?? 0) / 1000).toFixed(1)} s / ${((metrics.latency_ms.p95 ?? 0) / 1000).toFixed(1)} s`],
    ["Tokens", `${thousands(metrics.tokens.in)} in / ${thousands(metrics.tokens.out)} out`],
    ["Cost", `$${metrics.cost_usd.toFixed(4)}`],
    ["Spend today (all customers)", `$${metrics.spend_today_usd.toFixed(4)}`],
    ["Not verified by the check", `${metrics.grounding.not_grounded} of ${metrics.grounding.checked}`],
    ["Tool failures", `${metrics.tool_failures} of ${metrics.tool_calls}`],
    ["Model failures", String(metrics.model_failures)],
  ];

  return (
    <div className="flex flex-col gap-space-lg overflow-auto p-margin">
      <section>
        <h2 className="mb-space-sm font-label-sm uppercase text-on-surface-variant">Last {metrics.hours} hours</h2>
        <div className="grid grid-cols-2 gap-space-sm md:grid-cols-5">
          {stats.map(([label, value]) => (
            <div key={label} className="rounded-lg border border-outline-variant bg-surface-container-low p-space-sm">
              <p className="font-label-sm uppercase text-on-surface-variant">{label}</p>
              <p className="mt-1 font-mono-md text-on-surface">{value}</p>
            </div>
          ))}
        </div>
      </section>
      <section>
        <h2 className="mb-space-sm font-label-sm uppercase text-on-surface-variant">Recent staff actions</h2>
        {audit.length === 0 && <p className="font-body-sm text-on-surface-variant">None yet.</p>}
        {audit.map((a, i) => (
          <p key={i} className="border-b border-outline-variant py-1 font-body-sm text-on-surface">
            <span className="font-mono-sm text-on-surface-variant">{when(a.created_at)}</span> · {a.staff_name} ·{" "}
            <span className="font-label-md">{a.action.replaceAll("_", " ")}</span> · {a.target}
            {a.detail && <span className="text-on-surface-variant"> · {a.detail}</span>}
          </p>
        ))}
      </section>
    </div>
  );
}
