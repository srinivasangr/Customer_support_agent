"use client";

import { useState } from "react";
import type { Chat, Customer, Usage } from "@/lib/types";

export function Sidebar({
  customer,
  chats,
  activeId,
  onSelect,
  onNewChat,
  onSignOut,
  usage,
}: {
  customer: Customer;
  chats: Chat[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNewChat: () => void;
  onSignOut: () => void;
  usage: Usage | null;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [query, setQuery] = useState("");
  const shown = chats.filter((c) => c.title.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <aside className="fixed left-0 top-0 z-50 flex h-full w-[280px] flex-col justify-between border-r border-outline-variant bg-surface-container-low p-space-md">
      <div className="flex min-h-0 flex-col gap-space-md">
        <div className="flex items-center gap-space-sm px-space-xs pt-space-xs">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary font-headline-sm text-on-primary">
            C
          </div>
          <span className="font-headline-sm text-on-surface">Customer Support Agent</span>
        </div>

        <button
          type="button"
          onClick={onNewChat}
          className="flex h-9 w-full items-center justify-center gap-space-sm rounded-lg bg-primary-container font-label-lg text-on-primary-container transition-colors hover:bg-primary hover:text-on-primary"
        >
          <span className="material-symbols-outlined text-[20px]">add</span>
          <span>New chat</span>
        </button>

        <div className="relative flex items-center">
          <span className="material-symbols-outlined pointer-events-none absolute left-2.5 text-[18px] text-on-surface-variant">
            search
          </span>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search chats"
            className="h-9 w-full rounded-lg border border-outline-variant bg-surface pl-9 pr-3 font-body-sm text-on-surface placeholder:text-on-surface-variant focus:border-primary focus:outline-none"
          />
        </div>

        <div className="no-scrollbar flex min-h-0 flex-col gap-space-xs overflow-y-auto">
          <span className="px-space-sm pt-space-sm font-label-sm uppercase text-on-surface-variant">Your chats</span>
          {shown.length === 0 && <p className="px-space-sm font-body-sm text-on-surface-variant">No chats yet.</p>}
          {shown.map((chat) => (
            <button
              key={chat.id}
              type="button"
              onClick={() => onSelect(chat.id)}
              aria-current={chat.id === activeId ? "page" : undefined}
              className={`flex items-center gap-space-sm rounded-lg px-space-sm py-space-sm text-left font-body-md transition-colors ${
                chat.id === activeId
                  ? "bg-surface-container-high font-medium text-on-surface"
                  : "text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
              }`}
            >
              <span className="material-symbols-outlined text-[18px]">forum</span>
              <span className="truncate">{chat.title}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="relative flex flex-col gap-space-xs border-t border-outline-variant pt-space-md">
        <div className="flex items-center justify-between px-space-xs">
          <span className="font-label-sm text-on-surface-variant">Account</span>
          <button
            type="button"
            aria-label="Account options"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((v) => !v)}
            className="flex h-6 w-6 items-center justify-center rounded text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
          >
            <span className="material-symbols-outlined text-[18px]">more_vert</span>
          </button>
        </div>

        {menuOpen && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setMenuOpen(false)} aria-hidden />
            <div className="absolute bottom-full right-0 z-50 mb-2 w-56 rounded-xl border border-outline-variant bg-surface-container p-1 shadow-xl">
              <div className="border-b border-outline-variant px-2.5 py-2">
                <p className="truncate font-label-md font-medium text-on-surface">{customer.name}</p>
                <p className="truncate font-mono-sm text-on-surface-variant">{customer.email}</p>
              </div>
              <button
                type="button"
                onClick={onSignOut}
                className="flex w-full items-center gap-space-sm rounded-lg px-2.5 py-1.5 font-label-md text-on-surface-variant hover:bg-surface-container-high hover:text-error"
              >
                <span className="material-symbols-outlined text-[18px]">logout</span>
                <span>Sign out</span>
              </button>
            </div>
          </>
        )}

        <div className="flex items-center gap-space-sm px-space-xs">
          <div className="flex h-7 w-7 items-center justify-center rounded-full bg-primary font-label-md text-on-primary">
            {customer.name.split(" ").map((part) => part[0]).join("").slice(0, 2)}
          </div>
          <div className="min-w-0">
            <p className="truncate font-body-sm text-on-surface">{customer.name}</p>
            <p className="truncate font-mono-sm capitalize text-on-surface-variant">{customer.membership_tier} member</p>
          </div>
        </div>
        {usage && <UsageLine usage={usage} />}
      </div>
    </aside>
  );
}

/** Today's assistant allowance, so a customer is never surprised by the limit. */
function UsageLine({ usage }: { usage: Usage }) {
  const share = Math.min(1, usage.tokens_used / usage.token_limit);
  const thousands = (n: number) => `${Math.round(n / 1000)}k`;
  return (
    <div className="mt-space-sm flex flex-col gap-1 px-space-xs" title="Model tokens used today by your conversations">
      <div className="flex justify-between font-mono-sm text-on-surface-variant">
        <span>{usage.blocked ? "Chat paused by support" : "Today's allowance"}</span>
        <span>
          {thousands(usage.tokens_used)} / {thousands(usage.token_limit)} tokens
        </span>
      </div>
      <div className="h-1 rounded-full bg-surface-container-highest">
        <div className={`h-1 rounded-full ${share > 0.9 ? "bg-error" : "bg-primary"}`} style={{ width: `${share * 100}%` }} />
      </div>
    </div>
  );
}
