"use client";

import { useState } from "react";
import { costLabel, dollars, seconds } from "@/lib/api";
import type { Citation, Message, PendingAction, TraceSummary, Verdict } from "@/lib/types";

export type Step = { tool: string; label: string; state: "running" | "ok" | "failed" | "simulated" };

export type LiveTurn = {
  question: string;
  modality: "chat" | "voice";
  steps: Step[];
  text: string;
  verification?: Verdict;
  error?: string;
};

const STARTERS = [
  "Where is my order?",
  "I want to return an item",
  "Cancel my order",
  "How long do refunds take?",
];

export function Thread({
  messages,
  traces,
  stepsByTurn,
  live,
  pending,
  deciding,
  onDecide,
  onOpenTrace,
  onStarter,
}: {
  messages: Message[];
  traces: Record<number, TraceSummary>;
  stepsByTurn: Record<number, Step[]>;
  live: LiveTurn | null;
  pending: PendingAction[];
  deciding: string | null;
  onDecide: (action: PendingAction, decision: "confirm" | "cancel") => void;
  onOpenTrace: (turnNo: number) => void;
  onStarter: (text: string) => void;
}) {
  if (messages.length === 0 && !live) {
    return (
      <div className="flex flex-col items-center gap-space-md pt-space-xl text-center">
        <span className="material-symbols-outlined text-[36px] text-primary">support_agent</span>
        <h2 className="font-headline-md text-on-surface">Hi, I&apos;m the Shopnest support assistant.</h2>
        <p className="font-body-md text-on-surface-variant">
          Ask about your orders, deliveries, returns, refunds or your wallet.
        </p>
        <div className="mt-space-sm grid w-full grid-cols-2 gap-space-sm">
          {STARTERS.map((text) => (
            <button
              key={text}
              type="button"
              onClick={() => onStarter(text)}
              className="rounded-xl border border-outline-variant bg-surface-container-low p-space-md text-left font-body-sm text-on-surface transition-colors hover:bg-surface-container-high"
            >
              {text}
            </button>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-space-lg">
      {messages.map((m) =>
        m.role === "user" ? (
          <UserBubble key={m.id} text={m.content} voice={m.modality === "voice"} />
        ) : m.role === "staff" ? (
          <StaffMessage key={m.id} text={m.content} />
        ) : (
          <AgentMessage
            key={m.id}
            text={m.content}
            citations={m.citations}
            steps={stepsByTurn[m.turn_no]}
            trace={traces[m.turn_no]}
            onDetails={traces[m.turn_no] ? () => onOpenTrace(m.turn_no) : undefined}
          />
        ),
      )}

      {live && (
        <>
          <UserBubble text={live.question} voice={live.modality === "voice"} />
          <div className="flex flex-col gap-space-sm">
            <Steps steps={live.steps} />
            {live.text && <p className="whitespace-pre-line px-space-xs font-body-md leading-relaxed text-on-surface">{live.text}</p>}
            {!live.text && !live.error && live.steps.length === 0 && (
              <p className="px-space-xs font-body-sm text-on-surface-variant">Thinking…</p>
            )}
            {live.error && <p className="px-space-xs font-body-sm text-error">{live.error}</p>}
          </div>
        </>
      )}

      {pending.map((action) => (
        <ConfirmCard key={action.id} action={action} busy={deciding === action.id} onDecide={onDecide} />
      ))}
    </div>
  );
}

function UserBubble({ text, voice }: { text: string; voice: boolean }) {
  return (
    <div className="flex justify-end">
      <div className="flex max-w-[82%] items-start gap-2 rounded-xl bg-surface-container-high px-space-md py-space-sm text-on-surface shadow-sm">
        {voice && <span className="material-symbols-outlined mt-0.5 text-[16px] text-on-surface-variant">mic</span>}
        <p className="whitespace-pre-line font-body-md">{text}</p>
      </div>
    </div>
  );
}

function StaffMessage({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-space-xs rounded-xl border border-primary/30 bg-primary/5 p-space-md">
      <span className="flex items-center gap-1.5 font-label-md text-primary">
        <span className="material-symbols-outlined text-[16px]">support_agent</span>
        Support team
      </span>
      <p className="whitespace-pre-line font-body-md text-on-surface">{text}</p>
    </div>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  if (steps.length === 0) return null;
  return (
    <div className="flex flex-col gap-space-xs rounded-xl bg-surface-container-low p-space-md">
      {steps.map((step, i) => (
        <div key={i} className="flex items-center gap-space-sm">
          {step.state === "running" && (
            <span className="material-symbols-outlined animate-spin text-[16px] text-tertiary">sync</span>
          )}
          {step.state === "ok" && <span className="material-symbols-outlined text-[16px] text-primary">check_circle</span>}
          {step.state === "failed" && <span className="material-symbols-outlined text-[16px] text-error">cancel</span>}
          {step.state === "simulated" && <span className="material-symbols-outlined text-[16px] text-tertiary">bolt</span>}
          <span className={`font-body-sm ${step.state === "running" ? "text-on-surface" : "text-on-surface-variant"}`}>
            {step.label}
            {step.state === "running" ? "…" : ""}
          </span>
        </div>
      ))}
    </div>
  );
}

function AgentMessage({
  text,
  citations,
  steps,
  trace,
  onDetails,
}: {
  text: string;
  citations: Citation[];
  steps?: Step[];
  trace?: TraceSummary;
  onDetails?: () => void;
}) {
  const [open, setOpen] = useState<number | null>(null);
  const grounded = trace?.verdicts.grounding?.grounded;

  return (
    <div className="flex flex-col gap-space-sm">
      {steps && <Steps steps={steps} />}
      <p className="whitespace-pre-line px-space-xs font-body-md leading-relaxed text-on-surface">{text}</p>

      {citations.length > 0 && (
        <div className="flex flex-col gap-space-xs px-space-xs">
          <div className="flex flex-wrap gap-space-sm">
            {citations.map((c, i) => (
              <button
                key={i}
                type="button"
                onClick={() => setOpen(open === i ? null : i)}
                className="inline-flex h-6 items-center gap-1 rounded-full bg-surface-container-high px-2.5 font-mono-sm text-on-surface-variant hover:text-on-surface"
              >
                <span className="material-symbols-outlined text-[14px]">description</span>
                {c.source}
              </button>
            ))}
          </div>
          {open !== null && (
            <blockquote className="rounded-lg border-l-2 border-primary bg-surface-container-low p-space-sm font-body-sm text-on-surface-variant">
              {citations[open].text}
            </blockquote>
          )}
        </div>
      )}

      {trace && (
        <div className="flex flex-wrap items-center gap-space-sm px-space-xs font-mono-sm text-on-surface-variant">
          {grounded === true && (
            <span className="inline-flex items-center gap-1 rounded-full bg-primary/15 px-2 py-0.5 text-primary">
              <span className="material-symbols-outlined text-[14px]">verified</span>verified
            </span>
          )}
          {grounded === false && (
            <span className="inline-flex items-center gap-1 rounded-full bg-error/15 px-2 py-0.5 text-error">
              <span className="material-symbols-outlined text-[14px]">gpp_maybe</span>not verified
            </span>
          )}
          <span>{seconds(trace.total_ms)}</span>
          <span>·</span>
          <span>{(trace.tokens_in + trace.tokens_out).toLocaleString()} tokens</span>
          <span>·</span>
          <span>{costLabel(trace.cost_micros)}</span>
          {onDetails && (
            <button type="button" onClick={onDetails} className="text-primary hover:underline">
              Details
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function ConfirmCard({
  action,
  busy,
  onDecide,
}: {
  action: PendingAction;
  busy: boolean;
  onDecide: (action: PendingAction, decision: "confirm" | "cancel") => void;
}) {
  return (
    <div className="flex flex-col gap-space-md rounded-xl bg-surface-container p-space-md shadow-md">
      <div className="flex items-start gap-space-sm">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/15 text-primary">
          <span className="material-symbols-outlined text-[20px]">
            {action.kind === "cancel_order" ? "remove_shopping_cart" : "assignment_return"}
          </span>
        </div>
        <div className="flex flex-col gap-0.5">
          <span className="font-label-lg text-on-surface">Please confirm</span>
          <span className="font-body-sm text-on-surface">{action.summary}</span>
          <span className="font-mono-sm text-on-surface-variant">
            {dollars(action.amount_cents)} · nothing changes until you confirm · valid for 15 minutes
          </span>
        </div>
      </div>
      <div className="flex items-center justify-end gap-space-sm">
        <button
          type="button"
          autoFocus
          disabled={busy}
          onClick={() => onDecide(action, "cancel")}
          className="h-9 rounded-lg bg-surface-container-high px-space-md font-label-lg text-on-surface hover:bg-surface-container-highest disabled:opacity-60"
        >
          Cancel
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => onDecide(action, "confirm")}
          className="flex h-9 items-center gap-space-xs rounded-lg bg-primary-container px-space-md font-label-lg text-on-primary-container hover:bg-primary hover:text-on-primary disabled:opacity-60"
        >
          <span className="material-symbols-outlined text-[18px]">check</span>
          {busy ? "Working…" : "Confirm"}
        </button>
      </div>
    </div>
  );
}
