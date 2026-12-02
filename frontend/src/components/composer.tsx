import { FormEvent } from "react";

/** Text field with: "+" (attachments, not yet supported), dictation (mic), and send / start voice. */
export function Composer({
  value,
  onChange,
  onSend,
  onStartVoice,
  onDictate,
  dictating,
  disabled,
  maxWords,
}: {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  onStartVoice: () => void;
  onDictate: () => void;
  dictating: boolean;
  disabled: boolean;
  maxWords: number;
}) {
  const hasText = value.trim().length > 0;
  const words = value.trim() ? value.trim().split(/\s+/).length : 0;
  const tooLong = words > maxWords;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (disabled || tooLong) return;
    if (hasText) onSend();
    else onStartVoice();
  }

  return (
    <form
      onSubmit={submit}
      className="flex w-full items-center gap-space-sm rounded-full border border-outline-variant bg-surface-container-low px-space-md py-2 shadow-lg transition-colors focus-within:border-primary"
    >
      <button
        type="button"
        aria-label="Add attachment"
        title="Attachments are not supported yet"
        disabled
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-on-surface-variant opacity-50"
      >
        <span className="material-symbols-outlined text-[20px]">add</span>
      </button>

      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={dictating ? "Listening… speak your message" : "Ask Customer Support Agent…"}
        autoComplete="off"
        maxLength={4000}
        className="w-full border-none bg-transparent px-1 font-body-md text-on-surface placeholder:text-on-surface-variant focus:outline-none"
      />

      {words > maxWords * 0.8 && (
        <span className={`shrink-0 font-mono-sm ${tooLong ? "text-error" : "text-on-surface-variant"}`} title="Word limit per message">
          {words}/{maxWords}
        </span>
      )}

      <button
        type="button"
        aria-label={dictating ? "Stop dictation" : "Dictate"}
        aria-pressed={dictating}
        title={dictating ? "Stop dictation" : "Dictate a message"}
        onClick={onDictate}
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition-colors ${
          dictating
            ? "animate-pulse bg-error-container text-on-error-container"
            : "text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
        }`}
      >
        <span className="material-symbols-outlined text-[20px]">{dictating ? "stop" : "mic"}</span>
      </button>

      <button
        type="submit"
        disabled={disabled || tooLong}
        aria-label={hasText ? "Send" : "Start voice conversation"}
        title={hasText ? "Send" : "Start voice conversation"}
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary-container text-on-primary-container shadow-sm transition-colors hover:bg-primary hover:text-on-primary disabled:opacity-50"
      >
        <span className="material-symbols-outlined text-[20px]">{hasText ? "arrow_upward" : "graphic_eq"}</span>
      </button>
    </form>
  );
}
