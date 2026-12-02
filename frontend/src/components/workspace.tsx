"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Composer } from "@/components/composer";
import { ObservabilityDrawer } from "@/components/observability-drawer";
import { Sidebar } from "@/components/sidebar";
import { Thread, type LiveTurn, type Step } from "@/components/thread";
import { VoiceBar, type VoiceState } from "@/components/voice-bar";
import { api, ApiError, streamTurn } from "@/lib/api";
import type { Chat, Customer, Message, PendingAction, TraceSummary, TurnEvent, Usage } from "@/lib/types";
import { Voice } from "@/lib/voice";

const REFRESH_MS = 10_000;
const FILLER = "Let me check that for you.";

export function Workspace() {
  const router = useRouter();
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [chats, setChats] = useState<Chat[]>([]);
  const [chatId, setChatId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [pending, setPending] = useState<PendingAction[]>([]);
  const [traces, setTraces] = useState<TraceSummary[]>([]);
  const [stepsByTurn, setStepsByTurn] = useState<Record<number, Step[]>>({});
  const [live, setLive] = useState<LiveTurn | null>(null);
  const [draft, setDraft] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [deciding, setDeciding] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(true);
  const [drawerTurn, setDrawerTurn] = useState<number | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);

  const [voiceOn, setVoiceOn] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceState>("loading");
  const [voiceProgress, setVoiceProgress] = useState(0);
  const [transcript, setTranscript] = useState("");
  const [muted, setMuted] = useState(false);
  const [voiceSeconds, setVoiceSeconds] = useState(0);
  const [dictating, setDictating] = useState(false);
  const voice = useRef<Voice | null>(null);
  const dictation = useRef<Voice | null>(null);
  const busy = useRef(false);
  const bottom = useRef<HTMLDivElement>(null);

  const handleError = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) router.replace("/");
      else setNotice((error as Error).message);
    },
    [router],
  );

  const loadUsage = useCallback(() => {
    api<{ usage: Usage }>("/api/chats/usage").then((r) => setUsage(r.usage), () => undefined);
  }, []);
  useEffect(loadUsage, [loadUsage]);

  const loadChats = useCallback(async () => {
    const { chats } = await api<{ chats: Chat[] }>("/api/chats");
    setChats(chats);
    return chats;
  }, []);

  const loadChat = useCallback(async (id: string) => {
    const [detail, history] = await Promise.all([
      api<{ messages: Message[]; pending_actions: PendingAction[] }>(`/api/chats/${id}`),
      api<{ traces: TraceSummary[] }>(`/api/chats/${id}/traces`),
    ]);
    setMessages(detail.messages);
    setPending(detail.pending_actions);
    setTraces(history.traces);
    return history.traces;
  }, []);

  useEffect(() => {
    api<{ customer: Customer }>("/api/auth/me")
      .then(async ({ customer }) => {
        setCustomer(customer);
        const list = await loadChats();
        if (list[0]) {
          setChatId(list[0].id);
          const turns = await loadChat(list[0].id);
          setDrawerTurn(turns.at(-1)?.turn_no ?? null);
        }
      })
      .catch(handleError);
  }, [loadChats, loadChat, handleError]);

  useEffect(() => {
    if (!chatId) return;
    const timer = setInterval(() => {
      if (!busy.current) loadChat(chatId).catch(() => undefined);
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [chatId, loadChat]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, live, pending]);

  useEffect(() => {
    if (!voiceOn) return;
    const timer = setInterval(() => setVoiceSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [voiceOn]);

  async function selectChat(id: string) {
    setChatId(id);
    setStepsByTurn({});
    setNotice(null);
    const turns = await loadChat(id).catch(handleError);
    setDrawerTurn(turns?.at(-1)?.turn_no ?? null);
  }

  async function newChat() {
    const { chat } = await api<{ chat: Chat }>("/api/chats", { method: "POST" });
    setChats((list) => [chat, ...list]);
    setChatId(chat.id);
    setMessages([]);
    setPending([]);
    setTraces([]);
    setStepsByTurn({});
    setDrawerTurn(null);
    return chat.id;
  }

  /** Runs one turn. Returns the final answer, or null if it failed. */
  async function send(text: string, modality: "chat" | "voice"): Promise<string | null> {
    if (busy.current || !text.trim()) return null;
    busy.current = true;
    setNotice(null);
    const id = chatId ?? (await newChat());
    const steps: Step[] = [];
    let answer: string | null = null;
    let turnNo: number | null = null;
    let spokeFiller = false;
    setLive({ question: text, modality, steps: [], text: "" });

    const onEvent = (event: TurnEvent) => {
      switch (event.type) {
        case "turn.started":
          turnNo = event.turn_no;
          break;
        case "token":
          setLive((l) => l && { ...l, text: l.text + event.text });
          break;
        case "step.started":
          steps.push({ tool: event.tool, label: event.label, state: "running" });
          setLive((l) => l && { ...l, steps: [...steps] });
          if (modality === "voice" && !spokeFiller) {
            spokeFiller = true;
            voice.current?.speak(FILLER);
          }
          break;
        case "step.completed": {
          const running = steps.findLastIndex((s) => s.tool === event.tool && s.state === "running");
          if (running >= 0) steps[running] = { ...steps[running], state: event.ok ? "ok" : "failed" };
          setLive((l) => l && { ...l, steps: [...steps] });
          break;
        }
        case "chaos":
          for (const f of event.failures) {
            const prefix = f.simulated ? "Simulated failure" : "Recovered";
            steps.push({ tool: "chaos", label: `${prefix}: ${f.what} ${f.recovery}`, state: "simulated" });
          }
          setLive((l) => l && { ...l, steps: [...steps] });
          break;
        case "verification":
          setLive((l) => l && { ...l, verification: event });
          break;
        case "answer":
          answer = event.text;
          setLive((l) => l && { ...l, text: event.text });
          break;
        case "error":
          setLive((l) => l && { ...l, error: event.message });
          break;
      }
    };

    try {
      await streamTurn(id, text, modality, onEvent);
    } catch (error) {
      handleError(error);
    } finally {
      if (turnNo !== null && steps.length > 0) setStepsByTurn((all) => ({ ...all, [turnNo as number]: steps }));
      const turns = await loadChat(id).catch(() => null);
      if (turns?.length) setDrawerTurn(turns.at(-1)!.turn_no);
      setLive(null);
      busy.current = false;
      loadChats().catch(() => undefined);
      loadUsage();
    }
    return answer;
  }

  async function sendDraft() {
    const text = draft.trim();
    setDraft("");
    await send(text, "chat");
  }

  async function decide(action: PendingAction, decision: "confirm" | "cancel") {
    if (!chatId) return;
    setDeciding(action.id);
    try {
      await api(`/api/chats/${chatId}/actions/${action.id}`, { method: "POST", body: { decision } });
      await loadChat(chatId);
    } catch (error) {
      handleError(error);
    } finally {
      setDeciding(null);
    }
  }

  async function startVoice() {
    if (!Voice.supported()) {
      setNotice("Voice needs a recent Chrome or Edge, and a microphone.");
      return;
    }
    const session = new Voice();
    voice.current = session;
    setVoiceOn(true);
    setVoiceState("loading");
    setVoiceSeconds(0);
    setTranscript("");
    try {
      await session.load(
        {
          onPartial: (text) => {
            setTranscript(text);
            if (session.speaking && text.trim().split(/\s+/).length >= 2) {
              session.interrupt();
              setVoiceState("listening");
            }
          },
          onFinal: async (text) => {
            setTranscript("");
            if (busy.current) return;
            setVoiceState("thinking");
            const answer = await send(text, "voice");
            if (answer && voice.current === session) {
              setVoiceState("speaking");
              await session.speak(answer);
            }
            if (voice.current === session) setVoiceState("listening");
          },
          onError: (message) => setNotice(`Voice error: ${message}`),
        },
        setVoiceProgress,
        true,
      );
      await session.start();
      setVoiceState("listening");
    } catch (error) {
      setNotice(`Voice could not start: ${(error as Error).message}`);
      await endVoice();
    }
  }

  async function endVoice() {
    const session = voice.current;
    voice.current = null;
    setVoiceOn(false);
    setMuted(false);
    await session?.stop().catch(() => undefined);
  }

  function toggleMute() {
    setMuted((m) => {
      voice.current?.mute(!m);
      return !m;
    });
  }

  async function toggleDictation() {
    if (dictating) {
      await dictation.current?.stop().catch(() => undefined);
      dictation.current = null;
      setDictating(false);
      return;
    }
    if (!Voice.supported()) {
      setNotice("Dictation needs a recent Chrome or Edge, and a microphone.");
      return;
    }
    const session = new Voice();
    dictation.current = session;
    setDictating(true);
    try {
      await session.load(
        {
          onPartial: () => undefined,
          onFinal: (text) => setDraft((d) => (d ? `${d} ${text}` : text)),
          onError: (message) => setNotice(`Dictation error: ${message}`),
        },
        () => undefined,
        false,
      );
      await session.start();
    } catch (error) {
      setNotice(`Dictation could not start: ${(error as Error).message}`);
      dictation.current = null;
      setDictating(false);
    }
  }

  async function signOut() {
    await endVoice();
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/");
  }

  if (!customer) return <div className="min-h-screen bg-surface" />;

  const tracesByTurn = Object.fromEntries(traces.map((t) => [t.turn_no, t]));
  const title = chats.find((c) => c.id === chatId)?.title ?? "New chat";

  return (
    <div className="min-h-screen bg-surface">
      <Sidebar
        customer={customer}
        chats={chats}
        activeId={chatId}
        onSelect={selectChat}
        onNewChat={() => newChat().catch(handleError)}
        onSignOut={signOut}
        usage={usage}
      />

      <header
        className="fixed left-[280px] top-0 z-30 flex h-14 items-center justify-between bg-surface/80 px-margin backdrop-blur-xl transition-[right] duration-200"
        style={{ right: drawerOpen ? 440 : 0 }}
      >
        <div className="flex min-w-0 items-center gap-space-sm">
          <span className="h-2 w-2 shrink-0 rounded-full bg-primary" />
          <span className="truncate font-label-md uppercase tracking-wider text-on-surface-variant">{title}</span>
        </div>
        <button
          type="button"
          onClick={() => setDrawerOpen((v) => !v)}
          aria-expanded={drawerOpen}
          className="flex h-9 shrink-0 items-center gap-space-sm rounded-lg bg-surface-container-high px-space-md font-label-lg text-on-surface hover:bg-primary-container hover:text-on-primary-container"
        >
          <span className="material-symbols-outlined text-[18px]">monitoring</span>
          <span>Observability</span>
        </button>
      </header>

      <main
        className="flex min-h-screen flex-col px-margin pt-14 transition-[padding] duration-200"
        style={{ paddingLeft: 280, paddingRight: drawerOpen ? 440 : 0 }}
      >
        <div className="mx-auto flex w-full max-w-[760px] flex-1 flex-col justify-between pb-space-lg">
          <div className="pb-space-xl pt-space-lg">
            <Thread
              messages={messages}
              traces={tracesByTurn}
              stepsByTurn={stepsByTurn}
              live={live}
              pending={pending}
              deciding={deciding}
              onDecide={decide}
              onOpenTrace={(turnNo) => {
                setDrawerTurn(turnNo);
                setDrawerOpen(true);
              }}
              onStarter={(text) => send(text, "chat")}
            />
            <div ref={bottom} />
          </div>

          <div className="sticky bottom-space-md z-20 flex flex-col gap-space-xs">
            {notice && (
              <p role="alert" className="flex items-center justify-between gap-2 rounded-lg bg-error-container px-space-md py-space-sm font-body-sm text-on-error-container">
                <span>{notice}</span>
                <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss" className="material-symbols-outlined text-[18px]">
                  close
                </button>
              </p>
            )}
            {voiceOn ? (
              <VoiceBar
                state={voiceState}
                progress={voiceProgress}
                transcript={transcript}
                muted={muted}
                analyser={voice.current?.analyser}
                seconds={voiceSeconds}
                onToggleMute={toggleMute}
                onEnd={endVoice}
                onObservability={() => setDrawerOpen(true)}
              />
            ) : (
              <Composer
                value={draft}
                onChange={setDraft}
                onSend={sendDraft}
                onStartVoice={startVoice}
                onDictate={toggleDictation}
                dictating={dictating}
                disabled={live !== null}
                maxWords={usage?.max_message_words ?? 300}
              />
            )}
          </div>
        </div>
      </main>

      <ObservabilityDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        chatId={chatId}
        turnNo={drawerTurn}
        onSelectTurn={setDrawerTurn}
        traces={traces}
        isOperator={customer.permissions.includes("demo_operator")}
      />
    </div>
  );
}
