"use client";

import { useEffect, useState } from "react";
import { api, costLabel, seconds } from "@/lib/api";
import type { Failure, Metrics, ModelCall, Trace, TraceSummary } from "@/lib/types";

type Tab = "turn" | "session" | "chaos";

export function ObservabilityDrawer({
  open,
  onClose,
  chatId,
  turnNo,
  onSelectTurn,
  traces,
  isOperator,
}: {
  open: boolean;
  onClose: () => void;
  chatId: string | null;
  turnNo: number | null;
  onSelectTurn: (turnNo: number) => void;
  traces: TraceSummary[];
  isOperator: boolean;
}) {
  const [tab, setTab] = useState<Tab>("turn");
  const tabs: Tab[] = isOperator ? ["turn", "session", "chaos"] : ["turn", "session"];

  return (
    <aside
      aria-hidden={!open}
      className={`fixed right-0 top-0 z-40 flex h-full flex-col border-l border-outline-variant bg-surface-container-low transition-all duration-200 ${
        open ? "w-[440px]" : "w-0 overflow-hidden border-l-0"
      }`}
    >
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-outline-variant px-space-md">
        <div className="flex items-center gap-space-sm">
          <span className="material-symbols-outlined text-[18px] text-primary">monitoring</span>
          <span className="font-label-lg text-on-surface">Observability</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close observability"
          className="flex h-8 w-8 items-center justify-center rounded-lg text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
        >
          <span className="material-symbols-outlined text-[18px]">close</span>
        </button>
      </div>

      <div role="tablist" className="flex shrink-0 gap-space-xs border-b border-outline-variant px-space-md pt-space-sm">
        {tabs.map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            type="button"
            onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-space-sm pb-space-sm font-label-md capitalize ${
              tab === t ? "border-primary text-on-surface" : "border-transparent text-on-surface-variant hover:text-on-surface"
            }`}
          >
            {t === "chaos" ? "Chaos & metrics" : t}
          </button>
        ))}
      </div>

      <div className="no-scrollbar flex min-h-0 flex-1 flex-col gap-space-md overflow-y-auto p-space-md">
        {tab === "turn" && <TurnTab chatId={chatId} turnNo={turnNo} traces={traces} onSelectTurn={onSelectTurn} />}
        {tab === "session" && (
          <SessionTab traces={traces} onSelectTurn={(n) => { onSelectTurn(n); setTab("turn"); }} />
        )}
        {tab === "chaos" && isOperator && <ChaosTab />}
      </div>
    </aside>
  );
}

function TurnTab({
  chatId,
  turnNo,
  traces,
  onSelectTurn,
}: {
  chatId: string | null;
  turnNo: number | null;
  traces: TraceSummary[];
  onSelectTurn: (turnNo: number) => void;
}) {
  const [trace, setTrace] = useState<Trace | null>(null);

  useEffect(() => {
    setTrace(null);
    if (!chatId || turnNo === null) return;
    api<{ trace: Trace }>(`/api/chats/${chatId}/turns/${turnNo}/trace`).then((r) => setTrace(r.trace), () => undefined);
  }, [chatId, turnNo]);

  if (turnNo === null) return <Empty text="Send a message. Each answer's trace appears here." />;
  if (!trace) return <Empty text="Loading the trace…" />;

  const turnNumbers = traces.map((t) => t.turn_no);
  const index = turnNumbers.indexOf(turnNo);
  const search = trace.tool_calls.find((c) => c.tool === "search_policies");
  const results = (search?.result as { results?: { source: string; similarity: number; keyword_score: number }[] })?.results;
  const grounding = trace.verdicts.grounding;
  const fired = trace.verdicts.chaos ?? [];

  return (
    <>
      <div className="flex items-center justify-between">
        <div>
          <p className="font-label-lg text-on-surface">Turn {trace.turn_no}</p>
          <p className="font-mono-sm text-on-surface-variant">
            {trace.status} · {trace.prompt_version}
          </p>
        </div>
        <div className="flex items-center gap-1">
          <NavButton icon="chevron_left" disabled={index <= 0} onClick={() => onSelectTurn(turnNumbers[index - 1])} />
          <NavButton icon="chevron_right" disabled={index < 0 || index >= turnNumbers.length - 1} onClick={() => onSelectTurn(turnNumbers[index + 1])} />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-space-sm">
        <Stat label="End to end" value={seconds(trace.total_ms)} />
        <Stat label="First words" value={seconds(trace.first_token_ms)} />
        <Stat label="Tokens" value={`${trace.tokens_in.toLocaleString()} in / ${trace.tokens_out.toLocaleString()} out`} />
        <Stat label="Estimated cost" value={costLabel(trace.cost_micros)} />
      </div>

      {fired.length > 0 && (
        <Section title="Simulated failures">
          {fired.map((f) => (
            <div key={f.name} className="flex gap-space-sm">
              <span className="material-symbols-outlined text-[16px] text-tertiary">bolt</span>
              <p className="font-body-sm text-on-surface">
                {f.what} <span className="text-on-surface-variant">{f.recovery}</span>
              </p>
            </div>
          ))}
        </Section>
      )}

      <Section title="Timeline">
        {trace.spans.map((span, i) => (
          <div key={i} className="flex items-center gap-space-sm">
            <span className="w-32 shrink-0 truncate font-mono-sm text-on-surface-variant">{span.name}</span>
            <div className="relative h-2 flex-1 rounded-full bg-surface-container-high">
              <div
                className={`absolute h-2 rounded-full ${!span.ok ? "bg-error" : span.kind === "model" ? "bg-primary" : "bg-tertiary"}`}
                style={{
                  left: `${(span.start_ms / Math.max(trace.total_ms ?? 1, 1)) * 100}%`,
                  width: `${Math.max(1, (span.dur_ms / Math.max(trace.total_ms ?? 1, 1)) * 100)}%`,
                }}
              />
            </div>
            <span className="w-14 shrink-0 text-right font-mono-sm text-on-surface">{span.dur_ms} ms</span>
          </div>
        ))}
      </Section>

      {grounding && (
        <Section title="Grounding check">
          <p className={`font-body-sm ${grounding.grounded === false ? "text-error" : "text-on-surface"}`}>
            {grounding.grounded === true && "Every statement is supported by what the tools returned."}
            {grounding.grounded === false && "Some statements were not supported, so a safe reply was sent instead."}
            {grounding.grounded === null && "The check could not run."}
          </p>
          {grounding.unsupported.map((s, i) => (
            <p key={i} className="font-body-sm text-on-surface-variant">• {s}</p>
          ))}
        </Section>
      )}

      {results && results.length > 0 && (
        <Section title="Policy search">
          {results.map((r, i) => (
            <div key={i} className="flex items-center justify-between gap-space-sm">
              <span className="truncate font-body-sm text-on-surface">{r.source}</span>
              <span className="shrink-0 font-mono-sm text-on-surface-variant">
                meaning {r.similarity.toFixed(2)} · words {r.keyword_score.toFixed(1)}
              </span>
            </div>
          ))}
        </Section>
      )}

      <Section title={`Model calls (${trace.llm_calls.length})`}>
        {trace.llm_calls.map((call, i) => <ModelCallRow key={i} call={call} />)}
      </Section>

      <Section title={`Tool calls (${trace.tool_calls.length})`}>
        {trace.tool_calls.length === 0 && <p className="font-body-sm text-on-surface-variant">No tools were used.</p>}
        {trace.tool_calls.map((call, i) => (
          <details key={i} className="rounded-lg bg-surface-container p-space-sm">
            <summary className="flex cursor-pointer items-center justify-between font-body-sm text-on-surface">
              <span>{call.error ? "✕" : "✓"} {call.tool}</span>
              <span className="font-mono-sm text-on-surface-variant">{call.ms} ms</span>
            </summary>
            <Json label="Arguments" value={call.args} />
            <Json label={call.error ? "Error" : "Result"} value={call.error ?? call.result} />
          </details>
        ))}
      </Section>

      {trace.langfuse_url && (
        <a href={trace.langfuse_url} target="_blank" rel="noreferrer" className="font-label-md text-primary hover:underline">
          Open this turn in Langfuse ↗
        </a>
      )}
    </>
  );
}

function ModelCallRow({ call }: { call: ModelCall }) {
  return (
    <details className="rounded-lg bg-surface-container p-space-sm">
      <summary className="flex cursor-pointer items-center justify-between gap-space-sm font-body-sm text-on-surface">
        <span>
          {call.error ? "✕ " : ""}
          {call.role === "judge" ? "Grounding check" : "Agent"} <span className="font-mono-sm text-on-surface-variant">{call.model}</span>
        </span>
        <span className="shrink-0 font-mono-sm text-on-surface-variant">
          {call.tokens_in.toLocaleString()} in · {call.tokens_out} out · {call.ms} ms
        </span>
      </summary>
      {call.error && <p className="mt-space-xs font-body-sm text-error">{call.error}</p>}
      {call.tools_offered.length > 0 && (
        <p className="mt-space-xs font-mono-sm text-on-surface-variant">Tools offered: {call.tools_offered.join(", ")}</p>
      )}
      {call.messages_sent.map((m, i) => (
        <div key={i} className="mt-space-xs">
          <p className="font-label-sm uppercase text-on-surface-variant">{m.tool ? `tool · ${m.tool}` : m.role}</p>
          <pre className="whitespace-pre-wrap break-words font-mono-sm text-on-surface">
            {m.content || JSON.stringify(m.tool_calls, null, 1)}
          </pre>
        </div>
      ))}
      {call.response && (
        <div className="mt-space-xs border-t border-outline-variant pt-space-xs">
          <p className="font-label-sm uppercase text-primary">response</p>
          <pre className="whitespace-pre-wrap break-words font-mono-sm text-on-surface">
            {call.response.content || JSON.stringify(call.response.tool_calls, null, 1)}
          </pre>
        </div>
      )}
    </details>
  );
}

function SessionTab({ traces, onSelectTurn }: { traces: TraceSummary[]; onSelectTurn: (turnNo: number) => void }) {
  if (traces.length === 0) return <Empty text="No turns in this chat yet." />;
  const times = traces.map((t) => t.total_ms ?? 0).sort((a, b) => a - b);
  return (
    <>
      <div className="grid grid-cols-2 gap-space-sm">
        <Stat label="Turns" value={String(traces.length)} />
        <Stat label="Median answer" value={seconds(times[Math.floor((times.length - 1) / 2)])} />
        <Stat label="Tokens" value={`${traces.reduce((s, t) => s + t.tokens_in + t.tokens_out, 0).toLocaleString()}`} />
        <Stat label="Estimated cost" value={costLabel(traces.reduce((s, t) => s + t.cost_micros, 0))} />
        <Stat label="Escalated" value={String(traces.filter((t) => t.status === "escalated").length)} />
        <Stat label="Not verified" value={String(traces.filter((t) => t.verdicts.grounding?.grounded === false).length)} />
      </div>
      <Section title="Turns">
        {traces.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => onSelectTurn(t.turn_no)}
            className="flex items-center justify-between rounded-lg px-space-xs py-1 text-left hover:bg-surface-container-high"
          >
            <span className="font-body-sm text-on-surface">Turn {t.turn_no} · {t.status}</span>
            <span className="font-mono-sm text-on-surface-variant">{seconds(t.total_ms)} · {costLabel(t.cost_micros)}</span>
          </button>
        ))}
      </Section>
    </>
  );
}

function ChaosTab() {
  const [failures, setFailures] = useState<Failure[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);

  const load = () => {
    api<{ failures: Failure[] }>("/api/admin/chaos").then((r) => setFailures(r.failures), () => undefined);
    api<{ metrics: Metrics }>("/api/admin/metrics").then((r) => setMetrics(r.metrics), () => undefined);
  };
  useEffect(load, []);

  async function toggle(name: string, on: boolean) {
    const r = await api<{ failures: Failure[] }>("/api/admin/chaos", { method: "PUT", body: { name, on } });
    setFailures(r.failures);
  }

  async function reset() {
    const r = await api<{ failures: Failure[] }>("/api/admin/chaos/reset", { method: "POST" });
    setFailures(r.failures);
  }

  return (
    <>
      <p className="font-body-sm text-on-surface-variant">
        Demo only. Switch a failure on, then send a message. The chat shows a lightning step for each failure that fired, and the
        Turn tab shows how the agent recovered.
      </p>
      {failures.map((f) => (
        <label key={f.name} className="flex cursor-pointer items-center justify-between gap-space-sm rounded-lg bg-surface-container p-space-sm">
          <span className="font-body-sm text-on-surface">{f.description}</span>
          <input
            type="checkbox"
            role="switch"
            checked={f.on}
            onChange={(e) => toggle(f.name, e.target.checked)}
            className="peer sr-only"
          />
          <span
            aria-hidden
            className={`relative h-5 w-9 shrink-0 rounded-full transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-primary ${
              f.on ? "bg-error" : "bg-surface-container-highest"
            }`}
          >
            <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-on-surface transition-all ${f.on ? "left-[18px]" : "left-0.5"}`} />
          </span>
        </label>
      ))}
      <button
        type="button"
        onClick={reset}
        className="flex h-9 items-center justify-center gap-2 rounded-lg bg-surface-container-high font-label-lg text-on-surface hover:bg-surface-container-highest"
      >
        <span className="material-symbols-outlined text-[18px]">restart_alt</span>
        Turn all off
      </button>

      {metrics && (
        <Section title={`Last ${metrics.hours} hours, all customers`}>
          <div className="grid grid-cols-2 gap-space-sm">
            <Stat label="Turns" value={String(metrics.turns)} />
            <Stat label="Latency p50 / p95" value={`${seconds(metrics.latency_ms.p50)} / ${seconds(metrics.latency_ms.p95)}`} />
            <Stat label="Cost" value={`$${metrics.cost_usd.toFixed(4)}`} />
            <Stat label="Spend today" value={`$${metrics.spend_today_usd.toFixed(4)}`} />
            <Stat label="Escalated" value={String(metrics.escalated)} />
            <Stat label="Failed" value={String(metrics.failed)} />
            <Stat label="Not verified" value={`${metrics.grounding.not_grounded} of ${metrics.grounding.checked}`} />
            <Stat label="Tool failures" value={`${metrics.tool_failures} of ${metrics.tool_calls}`} />
          </div>
          <button type="button" onClick={load} className="self-start font-label-md text-primary hover:underline">
            Refresh
          </button>
        </Section>
      )}
    </>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-space-sm rounded-xl border border-outline-variant bg-surface p-space-md">
      <h3 className="font-label-sm uppercase text-on-surface-variant">{title}</h3>
      {children}
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-outline-variant bg-surface p-space-sm">
      <p className="font-label-sm uppercase text-on-surface-variant">{label}</p>
      <p className="mt-1 font-mono-md text-on-surface">{value}</p>
    </div>
  );
}

function Json({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="mt-space-xs">
      <p className="font-label-sm uppercase text-on-surface-variant">{label}</p>
      <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono-sm text-on-surface">
        {typeof value === "string" ? value : JSON.stringify(value, null, 1)}
      </pre>
    </div>
  );
}

function NavButton({ icon, disabled, onClick }: { icon: string; disabled: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="flex h-7 w-7 items-center justify-center rounded-lg text-on-surface-variant hover:bg-surface-container-high disabled:opacity-30"
    >
      <span className="material-symbols-outlined text-[18px]">{icon}</span>
    </button>
  );
}

function Empty({ text }: { text: string }) {
  return <p className="font-body-sm text-on-surface-variant">{text}</p>;
}
