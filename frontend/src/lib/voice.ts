/**
 * Voice in and out with Moonshine, running entirely in the browser (WebAssembly).
 * Models download on first use and are cached by the browser.
 */
import type { MicTranscriber, TextToSpeech } from "@moonshine-ai/moonshine-wasm";

export type ListenHandlers = {
  onPartial: (text: string) => void;
  onFinal: (text: string) => void;
  onError: (message: string) => void;
};

const VOICE = "kokoro_af_heart";

type Moonshine = typeof import("@moonshine-ai/moonshine-wasm");

/** Moonshine is served unbundled from /moonshine/ (see scripts/copy-moonshine.mjs), so the browser imports it
 * directly and its relative links to the WebAssembly and worker files resolve correctly. */
function loadMoonshine(): Promise<Moonshine> {
  return import(/* webpackIgnore: true */ `${window.location.origin}/moonshine/index.js`);
}

export class Voice {
  private mic?: MicTranscriber;
  private tts?: TextToSpeech;
  private levelStream?: MediaStream;
  private levelContext?: AudioContext;
  analyser?: AnalyserNode;

  static supported(): boolean {
    return typeof window !== "undefined" && window.crossOriginIsolated && !!navigator.mediaDevices;
  }

  /** Downloads the speech models. onProgress gets a 0..1 fraction. */
  async load(handlers: ListenHandlers, onProgress: (fraction: number) => void, withSpeech: boolean): Promise<void> {
    const moonshine = await loadMoonshine();
    this.mic = new moonshine.MicTranscriber()
      .language("en")
      .audioConstraints({ echoCancellation: true, noiseSuppression: true, autoGainControl: true })
      .onText((text) => handlers.onPartial(text))
      .onLine((line) => {
        if (line.text.trim()) handlers.onFinal(line.text.trim());
      })
      .onError((error) => handlers.onError(error.message))
      .onProgress((fraction) => onProgress(withSpeech ? fraction / 2 : fraction));
    await this.mic.load();
    if (withSpeech) {
      this.tts = new moonshine.TextToSpeech()
        .language("en_us")
        .voice(VOICE)
        .onProgress((fraction) => onProgress(0.5 + fraction / 2));
      await this.tts.load();
    }
  }

  async start(): Promise<void> {
    await this.mic?.start();
    this.levelStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    this.levelContext = new AudioContext();
    this.analyser = this.levelContext.createAnalyser();
    this.analyser.fftSize = 64;
    this.levelContext.createMediaStreamSource(this.levelStream).connect(this.analyser);
  }

  mute(muted: boolean): void {
    this.mic?.mute(muted);
  }

  get speaking(): boolean {
    return this.tts?.isTalking ?? false;
  }

  /** Speaks the text; resolves when finished or interrupted. */
  async speak(text: string): Promise<void> {
    if (!this.tts) return;
    await this.tts.say(text);
  }

  /** Stops speech immediately: used when the customer talks over the agent. */
  interrupt(): void {
    this.tts?.stop();
  }

  async stop(): Promise<void> {
    this.interrupt();
    await this.mic?.stop();
    this.mic?.close();
    this.tts?.close();
    this.levelStream?.getTracks().forEach((track) => track.stop());
    await this.levelContext?.close();
    this.mic = undefined;
    this.tts = undefined;
    this.analyser = undefined;
  }
}
