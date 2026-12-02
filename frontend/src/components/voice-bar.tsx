"use client";

import { useEffect, useRef } from "react";

export type VoiceState = "loading" | "listening" | "thinking" | "speaking";

const BARS = 28;

const LABELS: Record<VoiceState, string> = {
  loading: "Loading voice models",
  listening: "Listening…",
  thinking: "Thinking…",
  speaking: "Speaking…",
};

/** Bars that follow the microphone level. Drawn directly, without React re-renders, 60 times a second. */
function MicWaveform({ analyser, active }: { analyser?: AnalyserNode; active: boolean }) {
  const bars = useRef<(HTMLSpanElement | null)[]>([]);

  useEffect(() => {
    if (!analyser) return;
    const levels = new Uint8Array(analyser.frequencyBinCount);
    let frame = 0;
    const draw = () => {
      analyser.getByteFrequencyData(levels);
      bars.current.forEach((bar, i) => {
        if (bar) bar.style.height = `${4 + (active ? (levels[i % levels.length] / 255) * 32 : 0)}px`;
      });
      frame = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(frame);
  }, [analyser, active]);

  return (
    <div aria-hidden className="flex h-10 items-center gap-[3px]">
      {Array.from({ length: BARS }).map((_, i) => (
        <span key={i} ref={(el) => { bars.current[i] = el; }} className="w-[3px] rounded-full bg-primary transition-[height] duration-75" style={{ height: 4 }} />
      ))}
    </div>
  );
}

function AgentWaveform({ active }: { active: boolean }) {
  return (
    <div aria-hidden className="flex h-10 items-center gap-[3px]">
      {Array.from({ length: BARS }).map((_, i) => (
        <span
          key={i}
          className={`w-[3px] rounded-full ${active ? "wave-bar bg-tertiary" : "bg-outline/40"}`}
          style={{ height: `${10 + ((i * 37) % 22)}px`, animationDelay: `${(i % 7) * 0.1}s` }}
        />
      ))}
    </div>
  );
}

export function VoiceBar({
  state,
  progress,
  transcript,
  muted,
  analyser,
  seconds,
  onToggleMute,
  onEnd,
  onObservability,
}: {
  state: VoiceState;
  progress: number;
  transcript: string;
  muted: boolean;
  analyser?: AnalyserNode;
  seconds: number;
  onToggleMute: () => void;
  onEnd: () => void;
  onObservability: () => void;
}) {
  const time = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

  return (
    <div className="flex w-full flex-col gap-space-sm rounded-2xl border border-outline-variant bg-surface-container-low p-space-md shadow-lg">
      <div className="flex items-center justify-between gap-space-md">
        <div className="flex items-center gap-space-sm">
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              muted ? "bg-outline" : state === "speaking" ? "animate-pulse bg-tertiary" : "animate-pulse bg-primary"
            }`}
          />
          <span className="font-label-lg text-on-surface">{muted && state === "listening" ? "Muted" : LABELS[state]}</span>
          {state === "loading" ? (
            <span className="font-mono-sm text-on-surface-variant">{Math.round(progress * 100)}%</span>
          ) : (
            <span className="font-mono-sm text-on-surface-variant">{time}</span>
          )}
        </div>
        <button type="button" onClick={onObservability} className="font-label-md text-primary hover:underline">
          Observability
        </button>
      </div>

      {state === "loading" ? (
        <div className="h-2 w-full overflow-hidden rounded-full bg-surface-container-high">
          <div className="h-2 rounded-full bg-primary transition-all" style={{ width: `${Math.round(progress * 100)}%` }} />
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-space-md">
          <div className="flex flex-col gap-1">
            <span className="font-label-sm uppercase text-on-surface-variant">You</span>
            <MicWaveform analyser={analyser} active={!muted} />
          </div>
          <div className="flex flex-col gap-1">
            <span className="font-label-sm uppercase text-on-surface-variant">Agent</span>
            <AgentWaveform active={state === "speaking"} />
          </div>
        </div>
      )}

      <p className="min-h-[20px] text-center font-body-sm italic text-on-surface-variant" aria-live="polite">
        {state === "loading"
          ? "The first time, the speech models download to your browser. After that they load from cache."
          : transcript || (state === "listening" ? "Say something. You can talk over the agent to interrupt." : "")}
        {transcript && <span className="ml-0.5 inline-block h-3.5 w-px animate-pulse bg-primary align-middle" />}
      </p>

      <div className="flex items-center justify-center gap-space-sm">
        <button
          type="button"
          onClick={onToggleMute}
          disabled={state === "loading"}
          aria-pressed={muted}
          className="flex items-center gap-1.5 rounded-xl bg-surface-container-high px-3 py-2 font-label-md text-on-surface hover:bg-surface-container-highest disabled:opacity-50"
        >
          <span className="material-symbols-outlined text-[18px]">{muted ? "mic" : "mic_off"}</span>
          {muted ? "Unmute" : "Mute"}
        </button>
        <button
          type="button"
          onClick={onEnd}
          className="flex items-center gap-1.5 rounded-xl bg-error-container px-3 py-2 font-label-md text-on-error-container hover:opacity-90"
        >
          <span className="material-symbols-outlined text-[18px]">call_end</span>
          End voice
        </button>
      </div>
    </div>
  );
}
