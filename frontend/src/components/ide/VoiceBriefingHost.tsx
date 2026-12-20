import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Mic, MicOff, Square, Volume2, VolumeX } from "lucide-react";
import {
  BriefingPhase,
  BriefingTurnMessage,
  WorkspaceTabHint,
  sendVoiceBriefingTurn
} from "../../api/client";
import { SessionConfig } from "../../types/schemas";
import {
  BrowserSpeechRecognition,
  BrowserSpeechRecognitionEvent,
  getSpeechRecognitionCtor,
  isSpeechSynthesisSupported,
  speakTextChunked,
  stopAllVoiceSpeech,
  warmupVoiceSynthesis
} from "../../utils/voiceSpeech";
import { CodeFlightVoiceIcon } from "./CodeFlightVoiceIcon";

export interface VoiceBriefingHostProps {
  session: SessionConfig;
  assessmentTitle?: string;
  open: boolean;
  onClose: () => void;
  onOpenWorkspaceTab?: (tab: WorkspaceTabHint) => void;
  onBriefingFinished?: () => void;
}

type LiveVoiceState =
  | "IDLE"
  | "TAP_TO_START"
  | "SPEAKING"
  | "LISTENING"
  | "THINKING"
  | "MIC_BLOCKED";

const BRIEFING_BUDGET_SECONDS = 180;
const AUTO_SEND_SILENCE_MS = 1350;
const IDLE_LISTEN_TIMEOUT_MS = 12000;
const POST_SPEECH_MIC_DELAY_MS = 240;

function extractFirstName(rawName?: string | null): string {
  const clean = (rawName ?? "").trim();
  if (!clean) return "there";
  return clean.split(/\s+/)[0].slice(0, 30) || "there";
}

function buildInstantGreetingText(session: SessionConfig, assessmentTitle?: string): string {
  const name = extractFirstName(session.candidate_name);
  const title = (
    assessmentTitle ||
    session.assessment_title ||
    `${session.role_track.toUpperCase()} Engineering Assessment`
  ).trim();
  const duration = session.time_limit_minutes ?? 60;
  const vivaNote = session.voice_viva_enabled
    ? " We'll also have a short oral Voice Viva at the end."
    : "";
  return (
    `Hi ${name}, welcome to ${title}! I'm your CodeFlight assessment host. ` +
    `You have ${duration} minutes for this session.${vivaNote} ` +
    `Are you comfortable and ready to begin?`
  );
}

function formatClock(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export const VoiceBriefingHost: React.FC<VoiceBriefingHostProps> = ({
  session,
  assessmentTitle,
  open,
  onClose,
  onOpenWorkspaceTab,
  onBriefingFinished
}) => {
  const [phase, setPhase] = useState<BriefingPhase>("GREETING");
  const [voiceState, setVoiceState] = useState<LiveVoiceState>("IDLE");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [timeWarning, setTimeWarning] = useState(false);
  const [muted, setMuted] = useState(false);

  // Silent internal conversation memory (never rendered as a chat window)
  const historyRef = useRef<BriefingTurnMessage[]>([]);
  const phaseRef = useRef<BriefingPhase>("GREETING");
  const elapsedRef = useRef<number>(0);
  const qaTurnsRef = useRef<number>(0);
  const mutedRef = useRef<boolean>(false);
  const openRef = useRef<boolean>(open);
  openRef.current = open;

  const mountedRef = useRef(true);
  const initializedSessionRef = useRef<string | null>(null);
  const completedOnboardingRef = useRef<boolean>(false);
  const wasOpenRef = useRef<boolean>(false);
  const micDeniedRef = useRef<boolean>(false);
  const busyRef = useRef<boolean>(false);

  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const silenceTimerRef = useRef<number | null>(null);
  const idleListenTimerRef = useRef<number | null>(null);
  const postSpeechTimerRef = useRef<number | null>(null);
  const speakWatchdogRef = useRef<number | null>(null);
  const capturedSpeechRef = useRef<string>("");
  const pendingSpeechRef = useRef<string>("");
  const closeAfterSpeechRef = useRef<boolean>(false);
  const budgetExpiredRef = useRef<boolean>(false);

  const speechSynthSupported = useMemo(() => isSpeechSynthesisSupported(), []);
  const speechRecSupported = useMemo(() => Boolean(getSpeechRecognitionCtor()), []);

  const clearTimers = useCallback(() => {
    if (silenceTimerRef.current !== null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
    if (idleListenTimerRef.current !== null) {
      window.clearTimeout(idleListenTimerRef.current);
      idleListenTimerRef.current = null;
    }
    if (postSpeechTimerRef.current !== null) {
      window.clearTimeout(postSpeechTimerRef.current);
      postSpeechTimerRef.current = null;
    }
    if (speakWatchdogRef.current !== null) {
      window.clearTimeout(speakWatchdogRef.current);
      speakWatchdogRef.current = null;
    }
  }, []);

  const stopListening = useCallback(() => {
    if (silenceTimerRef.current !== null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
    if (idleListenTimerRef.current !== null) {
      window.clearTimeout(idleListenTimerRef.current);
      idleListenTimerRef.current = null;
    }
    const rec = recognitionRef.current;
    recognitionRef.current = null;
    if (rec) {
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      try {
        rec.stop();
      } catch {
        // Ignore stop errors if already stopped
      }
    }
  }, []);

  const stopEverything = useCallback(() => {
    clearTimers();
    stopListening();
    closeAfterSpeechRef.current = false;
    stopAllVoiceSpeech();
  }, [clearTimers, stopListening]);

  // Forward ref so speakHostLine -> startListening -> submitUtterance -> speakHostLine stays cycle-free
  const startListeningRef = useRef<() => void>(() => {});
  const submitUtteranceRef = useRef<(text: string) => Promise<void>>(async () => {});

  const speakHostLine = useCallback(
    (text: string, closeAfterFinish = false) => {
      const cleaned = text.trim();
      if (!cleaned) return;
      pendingSpeechRef.current = cleaned;
      closeAfterSpeechRef.current = closeAfterFinish;

      if (mutedRef.current || !speechSynthSupported) {
        if (closeAfterFinish) {
          completedOnboardingRef.current = true;
          onBriefingFinished?.();
          onClose();
        } else if (mountedRef.current) {
          setVoiceState("IDLE");
        }
        return;
      }

      stopListening();
      if (postSpeechTimerRef.current !== null) {
        window.clearTimeout(postSpeechTimerRef.current);
        postSpeechTimerRef.current = null;
      }
      if (speakWatchdogRef.current !== null) {
        window.clearTimeout(speakWatchdogRef.current);
        speakWatchdogRef.current = null;
      }

      let speechStarted = false;
      speakWatchdogRef.current = window.setTimeout(() => {
        speakWatchdogRef.current = null;
        if (!mountedRef.current || !openRef.current || speechStarted) return;
        const synthSpeaking =
          typeof window !== "undefined" &&
          "speechSynthesis" in window &&
          window.speechSynthesis.speaking;
        if (!synthSpeaking) {
          stopAllVoiceSpeech();
          setVoiceState("TAP_TO_START");
        }
      }, 700);

      speakTextChunked(cleaned, {
        rate: 1.03,
        onStart: () => {
          speechStarted = true;
          if (speakWatchdogRef.current !== null) {
            window.clearTimeout(speakWatchdogRef.current);
            speakWatchdogRef.current = null;
          }
          if (mountedRef.current && openRef.current) {
            setVoiceState("SPEAKING");
          }
        },
        onEnd: () => {
          speechStarted = true;
          if (speakWatchdogRef.current !== null) {
            window.clearTimeout(speakWatchdogRef.current);
            speakWatchdogRef.current = null;
          }
          if (!mountedRef.current || !openRef.current) return;
          if (closeAfterSpeechRef.current) {
            closeAfterSpeechRef.current = false;
            completedOnboardingRef.current = true;
            setVoiceState("IDLE");
            onBriefingFinished?.();
            onClose();
            return;
          }
          // Hands-free Gemini Live loop: auto-open mic right after Host finishes speaking
          if (speechRecSupported && !micDeniedRef.current && !busyRef.current) {
            postSpeechTimerRef.current = window.setTimeout(() => {
              if (mountedRef.current && openRef.current && !busyRef.current) {
                startListeningRef.current();
              }
            }, POST_SPEECH_MIC_DELAY_MS);
          } else {
            setVoiceState("IDLE");
          }
        },
        onBlockedOrError: (reason) => {
          speechStarted = true;
          if (speakWatchdogRef.current !== null) {
            window.clearTimeout(speakWatchdogRef.current);
            speakWatchdogRef.current = null;
          }
          if (!mountedRef.current || !openRef.current) return;
          if (reason === "not-allowed" || reason === "audio-busy") {
            setVoiceState("TAP_TO_START");
            return;
          }
          if (closeAfterSpeechRef.current) {
            closeAfterSpeechRef.current = false;
            completedOnboardingRef.current = true;
            onBriefingFinished?.();
            onClose();
            return;
          }
          setVoiceState("IDLE");
        }
      });
    },
    [onBriefingFinished, onClose, speechRecSupported, speechSynthSupported, stopListening]
  );

  const submitUtterance = useCallback(
    async (rawText: string) => {
      const cleaned = rawText.trim();
      if (!cleaned || busyRef.current || !openRef.current) return;

      busyRef.current = true;
      stopEverything();
      setVoiceState("THINKING");

      const currentPhase = phaseRef.current;
      const nextHistory: BriefingTurnMessage[] = [
        ...historyRef.current,
        { role: "candidate" as const, text: cleaned }
      ].slice(-12);
      historyRef.current = nextHistory;

      const usedQaBefore = qaTurnsRef.current;
      const nextQaTurns = currentPhase === "QA" ? usedQaBefore + 1 : usedQaBefore;

      try {
        const res = await sendVoiceBriefingTurn(session.session_id, {
          phase: currentPhase,
          candidate_message: cleaned,
          elapsed_seconds: elapsedRef.current,
          qa_turns_used: usedQaBefore,
          history: nextHistory.slice(-10)
        });
        if (!mountedRef.current || !openRef.current) return;

        phaseRef.current = res.next_phase;
        setPhase(res.next_phase);
        qaTurnsRef.current = nextQaTurns;
        setTimeWarning(res.time_warning);

        historyRef.current = [
          ...historyRef.current,
          { role: "host" as const, text: res.display_text }
        ].slice(-12);

        if (res.should_open_tab) {
          onOpenWorkspaceTab?.(res.should_open_tab);
        }

        const isDone = res.next_phase === "COMPLETED";
        if (isDone) {
          completedOnboardingRef.current = true;
        }
        busyRef.current = false;
        speakHostLine(res.spoken_text, isDone);
      } catch {
        busyRef.current = false;
        if (!mountedRef.current || !openRef.current) return;
        speakHostLine(
          "Sorry, I had a brief connection hiccup. Please go ahead and ask again, or jump right into coding whenever you're ready.",
          false
        );
      }
    },
    [onOpenWorkspaceTab, session.session_id, speakHostLine, stopEverything]
  );
  submitUtteranceRef.current = submitUtterance;

  const startListening = useCallback(() => {
    if (busyRef.current || !openRef.current) return;
    clearTimers();
    stopAllVoiceSpeech();
    closeAfterSpeechRef.current = false;

    const SpeechRecCtor = getSpeechRecognitionCtor();
    if (!SpeechRecCtor) {
      setVoiceState("MIC_BLOCKED");
      return;
    }

    try {
      stopListening();
      const rec = new SpeechRecCtor();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = "en-US";
      capturedSpeechRef.current = "";

      const resetIdleTimeout = () => {
        if (idleListenTimerRef.current !== null) {
          window.clearTimeout(idleListenTimerRef.current);
        }
        idleListenTimerRef.current = window.setTimeout(() => {
          if (!mountedRef.current) return;
          const pending = capturedSpeechRef.current.trim();
          capturedSpeechRef.current = "";
          stopListening();
          if (pending) {
            void submitUtteranceRef.current(pending);
          } else {
            setVoiceState("IDLE");
          }
        }, IDLE_LISTEN_TIMEOUT_MS);
      };

      const scheduleAutoSend = () => {
        if (silenceTimerRef.current !== null) {
          window.clearTimeout(silenceTimerRef.current);
        }
        silenceTimerRef.current = window.setTimeout(() => {
          if (!mountedRef.current) return;
          const pending = capturedSpeechRef.current.trim();
          if (pending) {
            capturedSpeechRef.current = "";
            stopListening();
            void submitUtteranceRef.current(pending);
          }
        }, AUTO_SEND_SILENCE_MS);
      };

      rec.onresult = (event: BrowserSpeechRecognitionEvent) => {
        if (!mountedRef.current || !openRef.current) return;
        let finalPart = "";
        let interimPart = "";
        for (let i = 0; i < event.results.length; i += 1) {
          const r = event.results[i];
          const text = r[0]?.transcript ?? "";
          if (r.isFinal) {
            finalPart += `${text} `;
          } else {
            interimPart += text;
          }
        }
        const combined = `${finalPart}${interimPart}`.trim();
        if (combined) {
          capturedSpeechRef.current = combined;
          resetIdleTimeout();
          scheduleAutoSend();
        }
      };

      rec.onerror = (ev) => {
        if (!mountedRef.current) return;
        const code = ev?.error || "";
        stopListening();
        if (code === "not-allowed" || code === "service-not-allowed") {
          micDeniedRef.current = true;
          setVoiceState("MIC_BLOCKED");
        } else {
          setVoiceState("IDLE");
        }
      };

      rec.onend = () => {
        if (!mountedRef.current) return;
        const pending = capturedSpeechRef.current.trim();
        capturedSpeechRef.current = "";
        if (pending && !busyRef.current && openRef.current) {
          void submitUtteranceRef.current(pending);
        } else if (!busyRef.current) {
          setVoiceState((curr) => (curr === "LISTENING" ? "IDLE" : curr));
        }
      };

      recognitionRef.current = rec;
      rec.start();
      setVoiceState("LISTENING");
      resetIdleTimeout();
    } catch {
      stopListening();
      setVoiceState("IDLE");
    }
  }, [clearTimers, stopListening]);
  startListeningRef.current = startListening;

  // Reset per session
  useEffect(() => {
    if (initializedSessionRef.current === session.session_id) return;
    initializedSessionRef.current = session.session_id;
    warmupVoiceSynthesis();
    historyRef.current = [];
    phaseRef.current = "GREETING";
    elapsedRef.current = 0;
    qaTurnsRef.current = 0;
    completedOnboardingRef.current = false;
    budgetExpiredRef.current = false;
    micDeniedRef.current = false;
    busyRef.current = false;
    setPhase("GREETING");
    setElapsedSeconds(0);
    setTimeWarning(false);
    setVoiceState("IDLE");
  }, [session.session_id]);

  // Handle opening / closing transitions cleanly (supports BOTH initial greeting & mid-exam re-open!)
  useEffect(() => {
    if (!open) {
      wasOpenRef.current = false;
      busyRef.current = false;
      stopEverything();
      setVoiceState("IDLE");
      return;
    }

    if (wasOpenRef.current) return;
    wasOpenRef.current = true;

    const timer = window.setTimeout(() => {
      if (!mountedRef.current || !openRef.current) return;

      // Case A: Re-opened mid-exam after onboarding already finished -> ready to answer any doubt immediately!
      if (completedOnboardingRef.current || phaseRef.current === "COMPLETED") {
        phaseRef.current = "QA";
        setPhase("QA");
        elapsedRef.current = 0;
        qaTurnsRef.current = 0;
        budgetExpiredRef.current = false;
        setElapsedSeconds(0);
        setTimeWarning(false);
        const name = extractFirstName(session.candidate_name);
        const quickPrompt = `Hi ${name}, I'm listening — what can I clarify for you?`;
        speakHostLine(quickPrompt, false);
        return;
      }

      // Case B: Fresh exam entry -> instant warm CodeFlight Host greeting!
      const greeting = buildInstantGreetingText(session, assessmentTitle);
      if (historyRef.current.length === 0) {
        historyRef.current = [{ role: "host", text: greeting }];
      }
      speakHostLine(greeting, false);
    }, 120);

    return () => window.clearTimeout(timer);
  }, [assessmentTitle, open, session, speakHostLine, stopEverything]);

  // Tick soft briefing timer while open & active
  useEffect(() => {
    if (!open || phase === "COMPLETED") return;
    const id = window.setInterval(() => {
      setElapsedSeconds((prev) => {
        const next = Math.min(BRIEFING_BUDGET_SECONDS, prev + 1);
        elapsedRef.current = next;
        if (BRIEFING_BUDGET_SECONDS - next <= 60) {
          setTimeWarning(true);
        }
        return next;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [open, phase]);

  // Gracefully wrap up if the 3-minute briefing budget expires
  useEffect(() => {
    if (
      open &&
      phase !== "COMPLETED" &&
      elapsedSeconds >= BRIEFING_BUDGET_SECONDS &&
      !busyRef.current &&
      !budgetExpiredRef.current
    ) {
      budgetExpiredRef.current = true;
      void submitUtterance("Let's start coding now");
    }
  }, [elapsedSeconds, open, phase, submitUtterance]);

  // Strict unmount cleanup
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopEverything();
    };
  }, [stopEverything]);

  // Primary orb/mic interaction: instant barge-in while speaking, send while listening, or start voice!
  const handleOrbOrMicClick = () => {
    if (voiceState === "THINKING") return;
    if (voiceState === "TAP_TO_START") {
      if (pendingSpeechRef.current) {
        speakHostLine(pendingSpeechRef.current, closeAfterSpeechRef.current);
      } else {
        startListening();
      }
      return;
    }
    if (voiceState === "LISTENING") {
      const pending = capturedSpeechRef.current.trim();
      capturedSpeechRef.current = "";
      stopListening();
      if (pending) {
        void submitUtterance(pending);
      } else {
        setVoiceState("IDLE");
      }
      return;
    }
    // SPEAKING or IDLE or MIC_BLOCKED -> instant barge-in & open live mic!
    micDeniedRef.current = false;
    startListening();
  };

  const handleToggleMute = () => {
    const nextMuted = !muted;
    setMuted(nextMuted);
    mutedRef.current = nextMuted;
    if (nextMuted) {
      stopAllVoiceSpeech();
      if (voiceState === "SPEAKING") {
        setVoiceState("IDLE");
      }
    } else if (pendingSpeechRef.current && voiceState === "IDLE") {
      speakHostLine(pendingSpeechRef.current, false);
    }
  };

  const handleStopAndDismiss = () => {
    stopEverything();
    completedOnboardingRef.current = true;
    onBriefingFinished?.();
    onClose();
  };

  if (!open) return null;

  const remainingSec = Math.max(0, BRIEFING_BUDGET_SECONDS - elapsedSeconds);
  const isActiveWave = voiceState === "SPEAKING" || voiceState === "LISTENING";

  const statusLabel =
    voiceState === "SPEAKING"
      ? "Speaking"
      : voiceState === "LISTENING"
      ? "Listening..."
      : voiceState === "THINKING"
      ? "Thinking..."
      : voiceState === "TAP_TO_START"
      ? "Tap orb to start"
      : voiceState === "MIC_BLOCKED"
      ? "Mic unavailable"
      : "Tap orb to ask";

  const barColor =
    voiceState === "LISTENING"
      ? "bg-emerald-400"
      : voiceState === "SPEAKING"
      ? "bg-indigo-400"
      : "bg-slate-500";

  const ringColor =
    voiceState === "LISTENING"
      ? "bg-emerald-400/35"
      : voiceState === "SPEAKING" || voiceState === "TAP_TO_START"
      ? "bg-indigo-500/40"
      : "bg-transparent";

  return (
    <div
      role="region"
      aria-label="CodeFlight Live Voice Host"
      className="fixed bottom-7 left-1/2 -translate-x-1/2 z-50 pointer-events-auto select-none"
    >
      <div className="flex items-center gap-2.5 pl-2 pr-2.5 py-2 rounded-full bg-slate-950/92 text-white border border-white/15 shadow-[0_12px_36px_rgba(15,23,42,0.38)] backdrop-blur-md">
        {/* Glowing CodeFlight Live Orb (Tap to start / interrupt / speak) */}
        <button
          type="button"
          onClick={handleOrbOrMicClick}
          title={
            voiceState === "SPEAKING"
              ? "Tap to interrupt & ask a question"
              : voiceState === "LISTENING"
              ? "Tap to send voice now"
              : "Tap to speak with CodeFlight Host"
          }
          className="relative w-10 h-10 rounded-full bg-gradient-to-br from-slate-800 via-slate-900 to-indigo-950 border border-white/20 flex items-center justify-center shrink-0 hover:scale-105 active:scale-95 transition-transform"
        >
          {(voiceState === "SPEAKING" ||
            voiceState === "LISTENING" ||
            voiceState === "TAP_TO_START") && (
            <span
              className={`absolute inset-0 rounded-full cf-orb-ring pointer-events-none ${ringColor}`}
            />
          )}
          <CodeFlightVoiceIcon className="relative w-5 h-5" />
        </button>

        {/* Live Voice Equalizer + Minimal Single-Line Status (Zero chat text!) */}
        <button
          type="button"
          onClick={handleOrbOrMicClick}
          className="flex items-center gap-2.5 pr-1 text-left focus:outline-none"
        >
          <div className="flex items-center gap-[3px] h-5 w-7 justify-center" aria-hidden="true">
            {[0, 120, 240, 150, 60].map((delayMs, i) => (
              <span
                key={i}
                style={{
                  animationDelay: `${delayMs}ms`,
                  height: isActiveWave ? "18px" : "5px"
                }}
                className={`w-[3px] rounded-full transition-all duration-200 ${barColor} ${
                  isActiveWave ? "cf-voice-bar" : "opacity-50"
                }`}
              />
            ))}
          </div>

          <div className="flex flex-col leading-tight min-w-[88px]">
            <span className="text-[11px] font-semibold text-white tracking-[-0.01em]">
              CodeFlight Host
            </span>
            <span
              className={`text-[10px] font-medium ${
                voiceState === "LISTENING"
                  ? "text-emerald-300"
                  : voiceState === "SPEAKING"
                  ? "text-indigo-300"
                  : voiceState === "TAP_TO_START"
                  ? "text-sky-300"
                  : voiceState === "MIC_BLOCKED"
                  ? "text-amber-300"
                  : "text-slate-400"
              }`}
            >
              {statusLabel}
            </span>
          </div>
        </button>

        {/* Subtle Briefing Countdown Pill (only amber highlight when time is low) */}
        <span
          title="Briefing time remaining"
          className={`px-2 py-0.5 rounded-full font-mono text-[10px] font-semibold border ${
            timeWarning
              ? "bg-amber-500/20 border-amber-400/40 text-amber-200"
              : "bg-white/5 border-white/10 text-slate-300"
          }`}
        >
          {formatClock(remainingSec)}
        </span>

        {/* Divider */}
        <span className="h-5 w-px bg-white/10 shrink-0" />

        {/* Mic / Barge-in Toggle */}
        {speechRecSupported && (
          <button
            type="button"
            onClick={handleOrbOrMicClick}
            disabled={voiceState === "THINKING"}
            title={
              voiceState === "LISTENING"
                ? "Done speaking"
                : voiceState === "SPEAKING"
                ? "Interrupt & speak"
                : "Speak to Host"
            }
            className={`w-8 h-8 rounded-full flex items-center justify-center transition shrink-0 disabled:opacity-40 ${
              voiceState === "LISTENING"
                ? "bg-emerald-500 hover:bg-emerald-400 text-slate-950 shadow-[0_0_12px_rgba(16,185,129,0.5)]"
                : "bg-white/10 hover:bg-white/20 text-white"
            }`}
          >
            {voiceState === "MIC_BLOCKED" ? (
              <MicOff className="w-3.5 h-3.5 text-amber-300" />
            ) : (
              <Mic className="w-3.5 h-3.5" />
            )}
          </button>
        )}

        {/* Mute / Unmute Speaker */}
        {speechSynthSupported && (
          <button
            type="button"
            onClick={handleToggleMute}
            title={muted ? "Unmute Host" : "Mute Host"}
            className="w-8 h-8 rounded-full bg-white/10 hover:bg-white/20 text-slate-200 hover:text-white flex items-center justify-center transition shrink-0"
          >
            {muted ? <VolumeX className="w-3.5 h-3.5 text-slate-400" /> : <Volume2 className="w-3.5 h-3.5" />}
          </button>
        )}

        {/* Stop / Dismiss Voice Host */}
        <button
          type="button"
          onClick={handleStopAndDismiss}
          title="Stop CodeFlight Voice Host"
          className="w-8 h-8 rounded-full bg-rose-500/20 hover:bg-rose-500 text-rose-300 hover:text-white border border-rose-400/30 flex items-center justify-center transition shrink-0"
        >
          <Square className="w-3 h-3 fill-current" />
        </button>
      </div>
    </div>
  );
};
