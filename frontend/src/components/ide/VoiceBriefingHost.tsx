import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Clock,
  Headphones,
  Loader2,
  Mic,
  Send,
  ShieldCheck,
  Square,
  Volume2,
  VolumeX,
  X
} from "lucide-react";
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

export interface VoiceBriefingHostProps {
  session: SessionConfig;
  assessmentTitle?: string;
  open: boolean;
  onClose: () => void;
  onOpenWorkspaceTab?: (tab: WorkspaceTabHint) => void;
  onBriefingFinished?: () => void;
}

const BRIEFING_BUDGET_SECONDS = 180;
const AUTO_SEND_SILENCE_MS = 1450;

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
    `Hi ${name}, welcome to ${title}! I'm your assessment host. ` +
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
  const [messages, setMessages] = useState<BriefingTurnMessage[]>([]);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [qaTurnsUsed, setQaTurnsUsed] = useState(0);
  const [turnsRemaining, setTurnsRemaining] = useState(6);
  const [timeWarning, setTimeWarning] = useState(false);

  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState("");
  const [draftInput, setDraftInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const [errorNote, setErrorNote] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const initializedSessionRef = useRef<string | null>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const silenceTimerRef = useRef<number | null>(null);
  const capturedSpeechRef = useRef<string>("");
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const autoCloseOnSpeakEndRef = useRef(false);

  // Refs for fresh state inside speech recognition callbacks
  const phaseRef = useRef<BriefingPhase>(phase);
  phaseRef.current = phase;
  const elapsedRef = useRef<number>(elapsedSeconds);
  elapsedRef.current = elapsedSeconds;
  const qaTurnsRef = useRef<number>(qaTurnsUsed);
  qaTurnsRef.current = qaTurnsUsed;
  const messagesRef = useRef<BriefingTurnMessage[]>(messages);
  messagesRef.current = messages;
  const thinkingRef = useRef<boolean>(thinking);
  thinkingRef.current = thinking;
  const voiceEnabledRef = useRef<boolean>(voiceEnabled);
  voiceEnabledRef.current = voiceEnabled;

  const speechSynthSupported = useMemo(() => isSpeechSynthesisSupported(), []);
  const speechRecSupported = useMemo(() => Boolean(getSpeechRecognitionCtor()), []);

  const clearSilenceTimer = useCallback(() => {
    if (silenceTimerRef.current !== null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
  }, []);

  const stopListening = useCallback(() => {
    clearSilenceTimer();
    const rec = recognitionRef.current;
    recognitionRef.current = null;
    if (rec) {
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      try {
        rec.stop();
      } catch {
        // Ignore stop errors if already inactive
      }
    }
    if (mountedRef.current) {
      setIsListening(false);
    }
  }, [clearSilenceTimer]);

  const stopHostSpeech = useCallback(() => {
    autoCloseOnSpeakEndRef.current = false;
    stopAllVoiceSpeech();
    if (mountedRef.current) {
      setIsSpeaking(false);
    }
  }, []);

  const speakHostLine = useCallback(
    (text: string, closeAfterFinish = false) => {
      if (!voiceEnabledRef.current || !speechSynthSupported || !text.trim()) {
        if (closeAfterFinish) {
          window.setTimeout(() => {
            if (mountedRef.current) {
              onBriefingFinished?.();
              onClose();
            }
          }, 900);
        }
        return;
      }

      autoCloseOnSpeakEndRef.current = closeAfterFinish;
      setAudioBlocked(false);
      speakTextChunked(text, {
        rate: 1.03,
        onStart: () => {
          if (mountedRef.current) {
            setIsSpeaking(true);
            setAudioBlocked(false);
          }
        },
        onEnd: () => {
          if (!mountedRef.current) return;
          setIsSpeaking(false);
          if (autoCloseOnSpeakEndRef.current) {
            autoCloseOnSpeakEndRef.current = false;
            onBriefingFinished?.();
            onClose();
          }
        },
        onBlockedOrError: (reason) => {
          if (!mountedRef.current) return;
          setIsSpeaking(false);
          if (reason === "not-allowed" || reason === "audio-busy") {
            setAudioBlocked(true);
          }
          if (autoCloseOnSpeakEndRef.current) {
            autoCloseOnSpeakEndRef.current = false;
            window.setTimeout(() => {
              if (mountedRef.current) {
                onBriefingFinished?.();
                onClose();
              }
            }, 900);
          }
        }
      });
    },
    [onBriefingFinished, onClose, speechSynthSupported]
  );

  // Reset state cleanly if session_id changes
  useEffect(() => {
    if (initializedSessionRef.current === session.session_id) return;
    initializedSessionRef.current = session.session_id;
    warmupVoiceSynthesis();
    const greeting = buildInstantGreetingText(session, assessmentTitle);
    setPhase("GREETING");
    setMessages([{ role: "host", text: greeting }]);
    setElapsedSeconds(0);
    setQaTurnsUsed(0);
    setTurnsRemaining(6);
    setTimeWarning(false);
    setDraftInput("");
    setLiveTranscript("");
    setErrorNote(null);
  }, [assessmentTitle, session]);

  // Speak initial greeting immediately when opened for the first time
  const hasSpokenInitialRef = useRef<string | null>(null);
  useEffect(() => {
    if (!open) {
      stopListening();
      stopHostSpeech();
      return;
    }
    if (
      hasSpokenInitialRef.current !== session.session_id &&
      messages.length === 1 &&
      messages[0].role === "host"
    ) {
      hasSpokenInitialRef.current = session.session_id;
      const greetingText = messages[0].text;
      const timer = window.setTimeout(() => {
        if (mountedRef.current) {
          speakHostLine(greetingText, false);
        }
      }, 120);
      return () => window.clearTimeout(timer);
    }
  }, [messages, open, session.session_id, speakHostLine, stopHostSpeech, stopListening]);

  // Tick briefing soft timer while open & active
  useEffect(() => {
    if (!open || phase === "COMPLETED") return;
    const id = window.setInterval(() => {
      setElapsedSeconds((prev) => {
        const next = Math.min(BRIEFING_BUDGET_SECONDS, prev + 1);
        if (BRIEFING_BUDGET_SECONDS - next <= 60) {
          setTimeWarning(true);
        }
        return next;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [open, phase]);

  // Scroll transcript smoothly to latest turn
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [messages, liveTranscript, thinking]);

  // Strict cleanup on unmount
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopListening();
      stopAllVoiceSpeech();
    };
  }, [stopListening]);

  const submitCandidateUtterance = useCallback(
    async (rawText: string) => {
      const cleaned = rawText.trim();
      if (!cleaned || thinkingRef.current) return;

      stopListening();
      stopHostSpeech();
      setErrorNote(null);
      setLiveTranscript("");
      setDraftInput("");

      const currentPhase = phaseRef.current;
      const nextHistory: BriefingTurnMessage[] = [
        ...messagesRef.current,
        { role: "candidate", text: cleaned }
      ];
      setMessages(nextHistory);
      setThinking(true);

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
        if (!mountedRef.current) return;

        setPhase(res.next_phase);
        setQaTurnsUsed(nextQaTurns);
        setTurnsRemaining(res.turns_remaining);
        setTimeWarning(res.time_warning);
        setMessages((prev) => [...prev, { role: "host", text: res.display_text }]);

        if (res.should_open_tab) {
          onOpenWorkspaceTab?.(res.should_open_tab);
        }

        const isDone = res.next_phase === "COMPLETED";
        speakHostLine(res.spoken_text, isDone);
      } catch (err) {
        if (!mountedRef.current) return;
        setErrorNote(
          err instanceof Error
            ? err.message
            : "Could not reach the Assessment Host. You can close this window and begin coding."
        );
      } finally {
        if (mountedRef.current) {
          setThinking(false);
        }
      }
    },
    [onOpenWorkspaceTab, session.session_id, speakHostLine, stopHostSpeech, stopListening]
  );

  // Auto-wrap when briefing 3-minute budget runs completely out
  const budgetExpiredHandledRef = useRef(false);
  useEffect(() => {
    if (
      open &&
      phase !== "COMPLETED" &&
      elapsedSeconds >= BRIEFING_BUDGET_SECONDS &&
      !thinking &&
      !budgetExpiredHandledRef.current
    ) {
      budgetExpiredHandledRef.current = true;
      void submitCandidateUtterance("Let's start coding now");
    }
  }, [elapsedSeconds, open, phase, submitCandidateUtterance, thinking]);

  const handleStartListening = useCallback(() => {
    if (thinkingRef.current || isListening) return;
    stopHostSpeech();
    setErrorNote(null);

    const SpeechRecCtor = getSpeechRecognitionCtor();
    if (!SpeechRecCtor) {
      setErrorNote(
        "Voice recognition is not supported in this browser. Use the quick buttons or type below."
      );
      return;
    }

    try {
      const rec = new SpeechRecCtor();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = "en-US";
      capturedSpeechRef.current = "";
      setLiveTranscript("");

      const scheduleAutoSend = () => {
        clearSilenceTimer();
        silenceTimerRef.current = window.setTimeout(() => {
          const textToSend = capturedSpeechRef.current.trim();
          if (textToSend && mountedRef.current) {
            capturedSpeechRef.current = "";
            void submitCandidateUtterance(textToSend);
          }
        }, AUTO_SEND_SILENCE_MS);
      };

      rec.onresult = (event: BrowserSpeechRecognitionEvent) => {
        if (!mountedRef.current) return;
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
        capturedSpeechRef.current = combined;
        setLiveTranscript(combined);
        if (combined.length > 0) {
          scheduleAutoSend();
        }
      };

      rec.onerror = (ev) => {
        if (!mountedRef.current) return;
        const code = ev?.error || "";
        if (code === "not-allowed" || code === "service-not-allowed") {
          setErrorNote(
            "Microphone permission was declined. You can tap a quick reply or type your question below."
          );
        }
        stopListening();
      };

      rec.onend = () => {
        if (!mountedRef.current) return;
        setIsListening(false);
        const pending = capturedSpeechRef.current.trim();
        if (pending && !thinkingRef.current) {
          capturedSpeechRef.current = "";
          void submitCandidateUtterance(pending);
        }
      };

      recognitionRef.current = rec;
      rec.start();
      setIsListening(true);
    } catch {
      setErrorNote("Could not start microphone. Tap a quick reply or type below.");
      stopListening();
    }
  }, [clearSilenceTimer, isListening, stopHostSpeech, stopListening, submitCandidateUtterance]);

  const handleStopAndSendVoice = useCallback(() => {
    const pending = capturedSpeechRef.current.trim();
    capturedSpeechRef.current = "";
    stopListening();
    if (pending) {
      void submitCandidateUtterance(pending);
    } else {
      setLiveTranscript("");
    }
  }, [stopListening, submitCandidateUtterance]);

  const handleCloseToWorkspace = useCallback(() => {
    stopListening();
    stopHostSpeech();
    onBriefingFinished?.();
    onClose();
  }, [onBriefingFinished, onClose, stopHostSpeech, stopListening]);

  if (!open) return null;

  const remainingBudgetSec = Math.max(0, BRIEFING_BUDGET_SECONDS - elapsedSeconds);
  const lastHostMessage = [...messages].reverse().find((m) => m.role === "host");

  const quickReplies: Array<{ label: string; text: string; primary?: boolean }> =
    phase === "GREETING"
      ? [
          { label: "Yes, I'm ready — let's begin!", text: "Yes, I am ready to begin.", primary: true },
          { label: "Give me a moment", text: "Wait a moment, I need a few seconds first." }
        ]
      : phase === "COMPLETED"
      ? []
      : [
          {
            label: "All clear — let's start coding",
            text: "No more questions, let's start coding!",
            primary: true
          },
          { label: "What is expected from me?", text: "What is expected from me in this test?" },
          ...(session.voice_viva_enabled
            ? [{ label: "How does Voice Viva work?", text: "How does the Voice Viva at the end work?" }]
            : [])
        ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/35 backdrop-blur-[2px]">
      <div className="w-full max-w-xl rounded-2xl bg-white border border-slate-200/90 shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
        {/* Header Bar */}
        <div className="px-4 py-3 bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="relative w-9 h-9 rounded-xl bg-indigo-500/20 border border-indigo-400/30 flex items-center justify-center shrink-0">
              <Headphones className="w-4 h-4 text-indigo-200" />
              {isSpeaking && (
                <span className="absolute -top-1 -right-1 flex h-2.5 w-2.5">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                  <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-400" />
                </span>
              )}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold tracking-[-0.01em] truncate">
                  Assessment Host
                </h2>
                <span className="px-1.5 py-0.5 rounded-md bg-white/10 border border-white/15 text-[10px] font-medium text-indigo-100">
                  {phase === "GREETING"
                    ? "Welcome"
                    : phase === "COMPLETED"
                    ? "Ready to Code"
                    : "Briefing & Q&A"}
                </span>
              </div>
              <p className="text-[11px] text-slate-300 truncate">
                {isSpeaking
                  ? "Speaking aloud..."
                  : isListening
                  ? "Listening to you..."
                  : thinking
                  ? "Responding..."
                  : "Live voice onboarding & doubt clearing"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {/* Briefing Countdown */}
            <span
              title="Briefing time budget"
              className={`px-2 py-1 rounded-lg font-mono text-[11px] font-semibold inline-flex items-center gap-1 border ${
                timeWarning
                  ? "bg-amber-500/20 border-amber-400/40 text-amber-200"
                  : "bg-white/10 border-white/15 text-slate-200"
              }`}
            >
              <Clock className="w-3 h-3" />
              {formatClock(remainingBudgetSec)}
            </span>

            {/* Voice Mute/Unmute Toggle */}
            {speechSynthSupported && (
              <button
                type="button"
                title={voiceEnabled ? "Mute Host Voice" : "Unmute Host Voice"}
                onClick={() => {
                  const next = !voiceEnabled;
                  setVoiceEnabled(next);
                  voiceEnabledRef.current = next;
                  if (!next) {
                    stopHostSpeech();
                  } else if (lastHostMessage) {
                    speakHostLine(lastHostMessage.text, false);
                  }
                }}
                className="p-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-white transition"
              >
                {voiceEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
              </button>
            )}

            {/* Minimize / Jump straight to workspace */}
            <button
              type="button"
              title="Close and start coding"
              onClick={handleCloseToWorkspace}
              className="p-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-slate-200 hover:text-white transition"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Audio Autoplay Fallback Banner (if browser blocked initial sound) */}
        {audioBlocked && lastHostMessage && (
          <div className="px-4 py-2 bg-indigo-50 border-b border-indigo-200 flex items-center justify-between gap-2 shrink-0">
            <span className="text-[11px] font-medium text-indigo-800">
              Your browser paused auto-play audio. Tap to hear the Host speak.
            </span>
            <button
              type="button"
              onClick={() => speakHostLine(lastHostMessage.text, false)}
              className="px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-semibold inline-flex items-center gap-1 transition shrink-0"
            >
              <Volume2 className="w-3 h-3" />
              <span>Hear Host</span>
            </button>
          </div>
        )}

        {/* Soft Briefing Time Warning */}
        {timeWarning && phase !== "COMPLETED" && (
          <div className="px-4 py-2 bg-amber-50 border-b border-amber-200 flex items-center justify-between gap-2 shrink-0">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-amber-800">
              <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0" />
              <span>
                Briefing time is running low ({turnsRemaining} Q&amp;A turn
                {turnsRemaining === 1 ? "" : "s"} left) — let&apos;s jump into coding soon!
              </span>
            </div>
            <button
              type="button"
              onClick={handleCloseToWorkspace}
              className="px-2.5 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-semibold shrink-0 transition"
            >
              Start Coding
            </button>
          </div>
        )}

        {/* Conversational Dialogue Stream */}
        <div className="flex-1 overflow-y-auto px-4 py-4 space-y-3 bg-[#fafbfc]">
          {messages.map((m, idx) => {
            const isHost = m.role === "host";
            const isLatestHost = isHost && idx === messages.length - 1;
            return (
              <div
                key={`${m.role}-${idx}`}
                className={`flex ${isHost ? "justify-start" : "justify-end"}`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-[13px] leading-relaxed shadow-[0_1px_2px_rgba(15,23,42,0.04)] ${
                    isHost
                      ? "bg-white border border-slate-200/90 text-slate-800 rounded-tl-sm"
                      : "bg-indigo-600 text-white rounded-tr-sm"
                  }`}
                >
                  <div className="flex items-center justify-between gap-3 mb-1">
                    <span
                      className={`text-[10px] font-semibold uppercase tracking-wider ${
                        isHost ? "text-indigo-600" : "text-indigo-100"
                      }`}
                    >
                      {isHost ? "Exam Host" : "You"}
                    </span>
                    {isLatestHost && speechSynthSupported && (
                      <button
                        type="button"
                        onClick={() => {
                          if (isSpeaking) {
                            stopHostSpeech();
                          } else {
                            setVoiceEnabled(true);
                            voiceEnabledRef.current = true;
                            speakHostLine(m.text, false);
                          }
                        }}
                        className="text-[10px] font-medium text-slate-500 hover:text-indigo-600 inline-flex items-center gap-1 transition"
                      >
                        {isSpeaking ? (
                          <>
                            <VolumeX className="w-3 h-3" />
                            <span>Stop</span>
                          </>
                        ) : (
                          <>
                            <Volume2 className="w-3 h-3" />
                            <span>Replay</span>
                          </>
                        )}
                      </button>
                    )}
                  </div>
                  <p className="whitespace-pre-wrap">{m.text}</p>
                </div>
              </div>
            );
          })}

          {liveTranscript && (
            <div className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-tr-sm px-3.5 py-2 bg-indigo-50 border border-indigo-200 text-indigo-800 text-xs italic">
                Listening: &ldquo;{liveTranscript}&rdquo;
              </div>
            </div>
          )}

          {thinking && (
            <div className="flex justify-start">
              <div className="rounded-2xl rounded-tl-sm px-3.5 py-2 bg-white border border-slate-200 text-slate-500 text-xs inline-flex items-center gap-2">
                <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-600" />
                <span>Host is replying...</span>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Interactive Controls Footer */}
        <div className="px-4 py-3.5 bg-white border-t border-slate-200 space-y-2.5 shrink-0">
          {errorNote && (
            <div className="px-3 py-1.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-[11px]">
              {errorNote}
            </div>
          )}

          {/* Quick Human Response Pills */}
          {quickReplies.length > 0 && (
            <div className="flex items-center gap-1.5 flex-wrap">
              {quickReplies.map((qr) => (
                <button
                  key={qr.label}
                  type="button"
                  disabled={thinking}
                  onClick={() => void submitCandidateUtterance(qr.text)}
                  className={`px-3 py-1.5 rounded-full text-[11px] font-semibold border transition disabled:opacity-50 ${
                    qr.primary
                      ? "bg-indigo-600 hover:bg-indigo-700 border-indigo-600 text-white shadow-xs"
                      : "bg-slate-50 hover:bg-slate-100 border-slate-200 text-slate-700"
                  }`}
                >
                  {qr.label}
                </button>
              ))}
            </div>
          )}

          {/* Primary Voice Control + Compact Text Input */}
          {phase === "COMPLETED" ? (
            <button
              type="button"
              onClick={handleCloseToWorkspace}
              className="w-full py-2.5 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs inline-flex items-center justify-center gap-2 shadow-sm transition"
            >
              <span>Enter Coding Workspace</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          ) : (
            <div className="flex items-center gap-2">
              {speechRecSupported &&
                (isListening ? (
                  <button
                    type="button"
                    onClick={handleStopAndSendVoice}
                    className="px-3.5 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-xs inline-flex items-center gap-2 shadow-sm shrink-0 transition"
                  >
                    <span className="relative flex h-2 w-2">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-white opacity-75" />
                      <span className="relative inline-flex rounded-full h-2 w-2 bg-white" />
                    </span>
                    <Square className="w-3 h-3 fill-current" />
                    <span>Send Voice</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={thinking}
                    onClick={handleStartListening}
                    className="px-3.5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white font-semibold text-xs inline-flex items-center gap-2 shadow-sm shrink-0 transition"
                  >
                    <Mic className="w-3.5 h-3.5" />
                    <span>Speak</span>
                  </button>
                ))}

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void submitCandidateUtterance(draftInput);
                }}
                className="flex-1 flex items-center gap-1.5"
              >
                <input
                  type="text"
                  value={draftInput}
                  onChange={(e) => setDraftInput(e.target.value)}
                  disabled={thinking}
                  placeholder={
                    phase === "GREETING"
                      ? "Say 'Yes, I'm ready' or ask a quick question..."
                      : "Ask any doubt about instructions, rules, or Voice Viva..."
                  }
                  className="flex-1 rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none transition"
                />
                <button
                  type="submit"
                  disabled={thinking || !draftInput.trim()}
                  title="Send message"
                  className="p-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 text-white transition shrink-0"
                >
                  <Send className="w-3.5 h-3.5" />
                </button>
              </form>

              <button
                type="button"
                onClick={handleCloseToWorkspace}
                className="px-3 py-2.5 rounded-xl border border-slate-200 hover:bg-slate-100 text-slate-700 font-semibold text-xs shrink-0 transition"
              >
                Start Coding
              </button>
            </div>
          )}

          {/* Fair-Exam Guardrail Note */}
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400 pt-0.5">
            <span className="inline-flex items-center gap-1">
              <ShieldCheck className="w-3 h-3 text-emerald-600" />
              <span>
                Proctor clarifies rules, problem context &amp; Voice Viva — never reveals hints or answers.
              </span>
            </span>
            {speechRecSupported && (
              <span className="hidden sm:inline shrink-0">Hands-free auto-send on pause</span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
