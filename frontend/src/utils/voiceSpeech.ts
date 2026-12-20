/**
 * Low-latency browser Voice Speech Engine shared across the Multi-Agent Voice Team:
 * - Agent 1: Voice Assessment Host / Proctor (`VoiceBriefingHost`)
 * - Agent 2: Technical Viva Interviewer (`VoiceVivaPanel`)
 *
 * Optimizations for near-instant (~50ms) human-like speech:
 * 1. Sentence-chunked Web Speech synthesis: splits text on sentence boundaries so
 *    sentence #1 starts playing immediately while subsequent chunks queue seamlessly.
 * 2. Natural voice selection preferring Google US English / Microsoft Aria / Samantha
 *    with async `voiceschanged` warm-up.
 * 3. Instant barge-in (`stopAllVoiceSpeech`) with generation-token cancellation so
 *    stale queued utterances can never fire after interruption or tab switch.
 * 4. Shared browser `SpeechRecognition` types & constructor lookup + human intent
 *    classifiers for conversational confirmation ("yes/ready" vs "wait/not yet").
 */

export interface BrowserSpeechRecognitionAlternative {
  transcript: string;
}

export interface BrowserSpeechRecognitionResult {
  isFinal: boolean;
  length: number;
  [index: number]: BrowserSpeechRecognitionAlternative;
}

export interface BrowserSpeechRecognitionEvent {
  resultIndex: number;
  results: {
    length: number;
    [index: number]: BrowserSpeechRecognitionResult;
  };
}

export interface BrowserSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: BrowserSpeechRecognitionEvent) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
}

export type BrowserSpeechRecognitionCtor = new () => BrowserSpeechRecognition;

export function getSpeechRecognitionCtor(): BrowserSpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: BrowserSpeechRecognitionCtor;
    webkitSpeechRecognition?: BrowserSpeechRecognitionCtor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

let cachedPreferredVoice: SpeechSynthesisVoice | null = null;
let voicesInitialized = false;
let activeSpeechGeneration = 0;

function resolvePreferredVoice(): SpeechSynthesisVoice | null {
  if (!isSpeechSynthesisSupported()) return null;
  const voices = window.speechSynthesis.getVoices?.() ?? [];
  if (voices.length === 0) return cachedPreferredVoice;

  // Prefer natural neural / studio-quality English voices in Chrome, Edge, Safari
  const preferred =
    voices.find((v) => /google us english/i.test(v.name)) ??
    voices.find((v) => /microsoft (aria|jenny|guy|ana).*online|natural/i.test(v.name)) ??
    voices.find((v) => /natural|samantha|daniel|karen/i.test(v.name) && /^en/i.test(v.lang)) ??
    voices.find((v) => v.lang.toLowerCase() === "en-us") ??
    voices.find((v) => v.lang.toLowerCase().startsWith("en"));

  if (preferred) {
    cachedPreferredVoice = preferred;
  }
  return cachedPreferredVoice;
}

export function warmupVoiceSynthesis(): void {
  if (!isSpeechSynthesisSupported() || voicesInitialized) return;
  voicesInitialized = true;
  resolvePreferredVoice();
  try {
    window.speechSynthesis.addEventListener?.("voiceschanged", () => {
      resolvePreferredVoice();
    });
  } catch {
    // Ignore listener errors in restricted WebViews
  }
}

/**
 * Split speech prose into natural sentence chunks so TTS begins on chunk 0 immediately
 * (~50ms time-to-first-audio) and avoids Chrome's 15-second long-utterance cutoff bug.
 */
export function splitSpeechChunks(text: string): string[] {
  const cleaned = text.replace(/[`*_#>]/g, "").replace(/\s+/g, " ").trim();
  if (!cleaned) return [];
  const rawParts = cleaned.split(/(?<=[.!?])\s+/);
  const chunks: string[] = [];

  for (const part of rawParts) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    // Keep chunks around <= 180 chars so each utterance stays crisp & responsive
    if (trimmed.length <= 180) {
      chunks.push(trimmed);
    } else {
      const subParts = trimmed.split(/(?<=[,;:])\s+/);
      let buffer = "";
      for (const sub of subParts) {
        if (!buffer) {
          buffer = sub;
        } else if (buffer.length + 1 + sub.length <= 170) {
          buffer = `${buffer} ${sub}`;
        } else {
          chunks.push(buffer);
          buffer = sub;
        }
      }
      if (buffer) chunks.push(buffer);
    }
  }
  return chunks.length > 0 ? chunks : [cleaned];
}

export function stopAllVoiceSpeech(): void {
  activeSpeechGeneration += 1;
  if (!isSpeechSynthesisSupported()) return;
  try {
    window.speechSynthesis.cancel();
  } catch {
    // Ignore TTS cancel errors
  }
}

export interface SpeakOptions {
  rate?: number;
  pitch?: number;
  onStart?: () => void;
  onEnd?: () => void;
  onBlockedOrError?: (reason: string) => void;
}

/**
 * Speak text using low-latency sentence-chunked Web Speech synthesis.
 * Automatically cancels any prior audio and uses a generation token so interrupted
 * callbacks never race with newer speech.
 */
export function speakTextChunked(text: string, options: SpeakOptions = {}): boolean {
  if (!isSpeechSynthesisSupported()) {
    options.onBlockedOrError?.("unsupported");
    return false;
  }

  const chunks = splitSpeechChunks(text);
  if (chunks.length === 0) {
    options.onEnd?.();
    return false;
  }

  warmupVoiceSynthesis();
  activeSpeechGeneration += 1;
  const generation = activeSpeechGeneration;

  try {
    window.speechSynthesis.cancel();
  } catch {
    // Ignore cancel failures
  }

  const voice = resolvePreferredVoice();
  const rate = options.rate ?? 1.02;
  const pitch = options.pitch ?? 1.0;
  let started = false;

  const speakIndex = (idx: number) => {
    if (generation !== activeSpeechGeneration) return;
    if (idx >= chunks.length) {
      options.onEnd?.();
      return;
    }

    try {
      const utterance = new SpeechSynthesisUtterance(chunks[idx]);
      utterance.lang = voice?.lang || "en-US";
      utterance.rate = rate;
      utterance.pitch = pitch;
      if (voice) {
        utterance.voice = voice;
      }

      utterance.onstart = () => {
        if (generation !== activeSpeechGeneration) return;
        if (!started) {
          started = true;
          options.onStart?.();
        }
      };

      utterance.onend = () => {
        if (generation !== activeSpeechGeneration) return;
        speakIndex(idx + 1);
      };

      utterance.onerror = (ev) => {
        if (generation !== activeSpeechGeneration) return;
        const errCode = (ev as SpeechSynthesisErrorEvent)?.error || "error";
        if (errCode === "interrupted" || errCode === "canceled") {
          return;
        }
        options.onBlockedOrError?.(errCode);
      };

      window.speechSynthesis.speak(utterance);
    } catch {
      if (generation === activeSpeechGeneration) {
        options.onBlockedOrError?.("exception");
      }
    }
  };

  speakIndex(0);
  return true;
}

const POSITIVE_CONFIRM_RE =
  /\b(yes|yeah|yep|yup|sure|ready|let'?s\s+(go|start|begin|move|continue)|start|begin|go\s+ahead|okay|ok|sounds\s+good|next|proceed|continue|i'?m\s+ready|i\s+am\s+ready|all\s+set)\b/i;
const NEGATIVE_WAIT_RE =
  /(?:^\s*no\b(?!\s+(?:more\s+)?questions?)|\b(?:not\s+yet|not\s+ready|wait|hold\s+on|one\s+second|one\s+minute|few\s+(?:seconds|minutes)|give\s+me\s+a|pause|hang\s+on|later|don'?t\s+start)\b)/i;

export type ConversationalIntent = "ready" | "wait" | "other";

export function classifyReadinessIntent(transcript: string): ConversationalIntent {
  const clean = transcript.trim();
  if (!clean) return "other";
  // Wait/not-ready phrases (e.g. "Hold on, give me a minute before we start") always take priority
  if (NEGATIVE_WAIT_RE.test(clean)) return "wait";
  if (POSITIVE_CONFIRM_RE.test(clean)) return "ready";
  return "other";
}
