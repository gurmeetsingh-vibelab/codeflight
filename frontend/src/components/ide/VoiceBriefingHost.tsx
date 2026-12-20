import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { GripVertical, Mic, MicOff, Square, Volume2, VolumeX } from "lucide-react";
import {
  BriefingPhase,
  BriefingTurnMessage,
  WorkspaceTabHint,
  sendVoiceBriefingTurn
} from "../../api/client";
import { SessionConfig } from "../../types/schemas";
import {
  GeminiLiveAudioPlayer,
  GeminiLiveMicStreamer,
  buildVoiceLiveWsUrl
} from "../../utils/geminiLiveAudio";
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
  onReady?: () => void;
}

type LiveVoiceState =
  | "CONNECTING"
  | "TAP_TO_START"
  | "SPEAKING"
  | "LISTENING"
  | "THINKING"
  | "IDLE"
  | "MIC_BLOCKED";

type EngineMode = "live" | "fallback";

const BRIEFING_BUDGET_SECONDS = 180;
const AUTO_SEND_SILENCE_MS = 1350;
const IDLE_LISTEN_TIMEOUT_MS = 12000;
const POST_SPEECH_MIC_DELAY_MS = 240;
const DEFAULT_PILL_WIDTH = 344;
const DEFAULT_PILL_HEIGHT = 58;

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

function computeCenteredBottomPos(pillW: number, pillH: number): { x: number; y: number } {
  if (typeof window === "undefined") return { x: 24, y: 24 };
  const x = Math.max(12, Math.round((window.innerWidth - pillW) / 2));
  const y = Math.max(48, Math.round(window.innerHeight - pillH - 28));
  return { x, y };
}

function clampPosToViewport(
  x: number,
  y: number,
  pillW: number,
  pillH: number
): { x: number; y: number } {
  if (typeof window === "undefined") return { x, y };
  const maxX = Math.max(12, window.innerWidth - pillW - 12);
  const maxY = Math.max(48, window.innerHeight - pillH - 26);
  return {
    x: Math.min(maxX, Math.max(12, Math.round(x))),
    y: Math.min(maxY, Math.max(48, Math.round(y)))
  };
}

export const VoiceBriefingHost: React.FC<VoiceBriefingHostProps> = ({
  session,
  assessmentTitle,
  open,
  onClose,
  onOpenWorkspaceTab,
  onBriefingFinished,
  onReady
}) => {
  const [engineMode, setEngineMode] = useState<EngineMode>("live");
  const [voiceState, setVoiceState] = useState<LiveVoiceState>("CONNECTING");
  const [audioLevel, setAudioLevel] = useState<number>(0);
  const [elapsedSeconds, setElapsedSeconds] = useState<number>(0);
  const [timeWarning, setTimeWarning] = useState<boolean>(false);
  const [speakerMuted, setSpeakerMuted] = useState<boolean>(false);
  const [micMuted, setMicMuted] = useState<boolean>(false);

  // Draggable floating position (starts cleanly at bottom-center)
  const pillRef = useRef<HTMLDivElement | null>(null);
  const [pos, setPos] = useState<{ x: number; y: number }>(() =>
    computeCenteredBottomPos(DEFAULT_PILL_WIDTH, DEFAULT_PILL_HEIGHT)
  );
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const hasUserMovedRef = useRef<boolean>(false);
  const dragOriginRef = useRef<{
    pointerX: number;
    pointerY: number;
    startX: number;
    startY: number;
    moved: boolean;
  } | null>(null);
  const suppressNextClickRef = useRef<boolean>(false);

  // Shared lifecycle refs
  const mountedRef = useRef(true);
  const openRef = useRef(open);
  openRef.current = open;
  const initializedSessionRef = useRef<string | null>(null);
  const completedOnboardingRef = useRef<boolean>(false);
  const hasGreetedOnceRef = useRef<boolean>(false);
  const readySignaledRef = useRef<boolean>(false);
  const onReadyRef = useRef(onReady);
  onReadyRef.current = onReady;
  const wasOpenRef = useRef<boolean>(false);

  const signalHostReady = useCallback(() => {
    if (!readySignaledRef.current) {
      readySignaledRef.current = true;
      onReadyRef.current?.();
    }
  }, []);

  const markSessionGreeted = useCallback(() => {
    hasGreetedOnceRef.current = true;
    try {
      window.sessionStorage.setItem(`codeflight_host_greeted_${session.session_id}`, "1");
    } catch {
      // Ignore storage failures
    }
  }, [session.session_id]);
  const speakerMutedRef = useRef<boolean>(false);
  const micMutedRef = useRef<boolean>(false);
  const engineModeRef = useRef<EngineMode>("live");
  engineModeRef.current = engineMode;

  // Gemini Live WebSocket + Web Audio refs
  const wsRef = useRef<WebSocket | null>(null);
  const playerRef = useRef<GeminiLiveAudioPlayer | null>(null);
  const micStreamerRef = useRef<GeminiLiveMicStreamer | null>(null);
  const liveReadyRef = useRef<boolean>(false);
  const liveSampleRateRef = useRef<number>(24000);
  const isHostPlayingRef = useRef<boolean>(false);
  const pendingCloseOnAudioEndRef = useRef<boolean>(false);
  const micUnavailableRef = useRef<boolean>(false);

  // Fallback HTTP + Browser Web Speech refs (used only if Gemini Live API is unconfigured)
  const fbHistoryRef = useRef<BriefingTurnMessage[]>([]);
  const fbPhaseRef = useRef<BriefingPhase>("GREETING");
  const fbElapsedRef = useRef<number>(0);
  const fbQaTurnsRef = useRef<number>(0);
  const fbBusyRef = useRef<boolean>(false);
  const fbRecRef = useRef<BrowserSpeechRecognition | null>(null);
  const fbSilenceTimerRef = useRef<number | null>(null);
  const fbIdleTimerRef = useRef<number | null>(null);
  const fbPostSpeechTimerRef = useRef<number | null>(null);
  const fbWatchdogRef = useRef<number | null>(null);
  const fbCapturedRef = useRef<string>("");
  const fbPendingSpeechRef = useRef<string>("");
  const fbCloseAfterRef = useRef<boolean>(false);
  const fbBudgetExpiredRef = useRef<boolean>(false);

  const speechSynthSupported = useMemo(() => isSpeechSynthesisSupported(), []);
  const speechRecSupported = useMemo(() => Boolean(getSpeechRecognitionCtor()), []);

  // Re-center or clamp smoothly on window resize & initial open measurement
  useEffect(() => {
    if (!open) return;
    const syncBounds = () => {
      const rect = pillRef.current?.getBoundingClientRect();
      const w = rect?.width || DEFAULT_PILL_WIDTH;
      const h = rect?.height || DEFAULT_PILL_HEIGHT;
      if (!hasUserMovedRef.current) {
        setPos(computeCenteredBottomPos(w, h));
      } else {
        setPos((prev) => clampPosToViewport(prev.x, prev.y, w, h));
      }
    };
    const raf = window.requestAnimationFrame(syncBounds);
    window.addEventListener("resize", syncBounds);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener("resize", syncBounds);
    };
  }, [open]);

  // Smooth GPU-composited pointer dragging anywhere on the pill
  const handlePointerDownPill = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    dragOriginRef.current = {
      pointerX: e.clientX,
      pointerY: e.clientY,
      startX: pos.x,
      startY: pos.y,
      moved: false
    };

    const onPointerMove = (ev: PointerEvent) => {
      const origin = dragOriginRef.current;
      if (!origin) return;
      const dx = ev.clientX - origin.pointerX;
      const dy = ev.clientY - origin.pointerY;
      if (!origin.moved && Math.hypot(dx, dy) < 5) return;

      if (!origin.moved) {
        origin.moved = true;
        hasUserMovedRef.current = true;
        setIsDragging(true);
      }
      const rect = pillRef.current?.getBoundingClientRect();
      const w = rect?.width || DEFAULT_PILL_WIDTH;
      const h = rect?.height || DEFAULT_PILL_HEIGHT;
      setPos(clampPosToViewport(origin.startX + dx, origin.startY + dy, w, h));
    };

    const onPointerUp = () => {
      const origin = dragOriginRef.current;
      dragOriginRef.current = null;
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", onPointerUp);
      if (origin?.moved) {
        suppressNextClickRef.current = true;
        window.setTimeout(() => {
          suppressNextClickRef.current = false;
        }, 60);
      }
      setIsDragging(false);
    };

    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    window.addEventListener("pointercancel", onPointerUp);
  };

  // --- Teardown helpers ---
  const clearFallbackTimers = useCallback(() => {
    if (fbSilenceTimerRef.current !== null) {
      window.clearTimeout(fbSilenceTimerRef.current);
      fbSilenceTimerRef.current = null;
    }
    if (fbIdleTimerRef.current !== null) {
      window.clearTimeout(fbIdleTimerRef.current);
      fbIdleTimerRef.current = null;
    }
    if (fbPostSpeechTimerRef.current !== null) {
      window.clearTimeout(fbPostSpeechTimerRef.current);
      fbPostSpeechTimerRef.current = null;
    }
    if (fbWatchdogRef.current !== null) {
      window.clearTimeout(fbWatchdogRef.current);
      fbWatchdogRef.current = null;
    }
  }, []);

  const stopFallbackRecognition = useCallback(() => {
    const rec = fbRecRef.current;
    fbRecRef.current = null;
    if (rec) {
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      try {
        rec.stop();
      } catch {
        // Ignore
      }
    }
  }, []);

  const teardownGeminiLive = useCallback(() => {
    liveReadyRef.current = false;
    isHostPlayingRef.current = false;
    pendingCloseOnAudioEndRef.current = false;

    const mic = micStreamerRef.current;
    micStreamerRef.current = null;
    if (mic) {
      mic.stop();
    }

    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      ws.onclose = null;
      if (ws.readyState === WebSocket.OPEN) {
        try {
          ws.send(JSON.stringify({ type: "stop" }));
        } catch {
          // Ignore send errors on teardown
        }
      }
      try {
        ws.close();
      } catch {
        // Ignore close errors
      }
    }

    const player = playerRef.current;
    playerRef.current = null;
    if (player) {
      player.close();
    }
  }, []);

  const teardownAll = useCallback(() => {
    teardownGeminiLive();
    clearFallbackTimers();
    stopFallbackRecognition();
    fbCloseAfterRef.current = false;
    fbBusyRef.current = false;
    stopAllVoiceSpeech();
    if (mountedRef.current) {
      setAudioLevel(0);
    }
  }, [clearFallbackTimers, stopFallbackRecognition, teardownGeminiLive]);

  // --- Graceful Fallback Engine (HTTP + Browser Speech when Live API key is absent) ---
  const fbStartListenRef = useRef<() => void>(() => {});
  const fbSubmitRef = useRef<(text: string) => Promise<void>>(async () => {});

  const fbSpeak = useCallback(
    (text: string, closeAfter = false) => {
      const cleaned = text.trim();
      if (!cleaned) return;
      fbPendingSpeechRef.current = cleaned;
      fbCloseAfterRef.current = closeAfter;

      if (speakerMutedRef.current || !speechSynthSupported) {
        if (closeAfter) {
          completedOnboardingRef.current = true;
          onBriefingFinished?.();
          onClose();
        } else if (mountedRef.current) {
          setVoiceState("IDLE");
        }
        return;
      }

      stopFallbackRecognition();
      clearFallbackTimers();

      let started = false;
      fbWatchdogRef.current = window.setTimeout(() => {
        fbWatchdogRef.current = null;
        if (!mountedRef.current || !openRef.current || started) return;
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
          started = true;
          if (fbWatchdogRef.current !== null) {
            window.clearTimeout(fbWatchdogRef.current);
            fbWatchdogRef.current = null;
          }
          if (mountedRef.current && openRef.current) {
            setVoiceState("SPEAKING");
          }
        },
        onEnd: () => {
          started = true;
          clearFallbackTimers();
          if (!mountedRef.current || !openRef.current) return;
          if (fbCloseAfterRef.current) {
            fbCloseAfterRef.current = false;
            completedOnboardingRef.current = true;
            setVoiceState("IDLE");
            onBriefingFinished?.();
            onClose();
            return;
          }
          if (speechRecSupported && !micUnavailableRef.current && !micMutedRef.current && !fbBusyRef.current) {
            fbPostSpeechTimerRef.current = window.setTimeout(() => {
              if (mountedRef.current && openRef.current && !fbBusyRef.current) {
                fbStartListenRef.current();
              }
            }, POST_SPEECH_MIC_DELAY_MS);
          } else {
            setVoiceState("IDLE");
          }
        },
        onBlockedOrError: (reason) => {
          started = true;
          clearFallbackTimers();
          if (!mountedRef.current || !openRef.current) return;
          if (reason === "not-allowed" || reason === "audio-busy") {
            setVoiceState("TAP_TO_START");
            return;
          }
          setVoiceState("IDLE");
        }
      });
    },
    [
      clearFallbackTimers,
      onBriefingFinished,
      onClose,
      speechRecSupported,
      speechSynthSupported,
      stopFallbackRecognition
    ]
  );

  const fbSubmit = useCallback(
    async (rawText: string) => {
      const cleaned = rawText.trim();
      if (!cleaned || fbBusyRef.current || !openRef.current) return;

      fbBusyRef.current = true;
      clearFallbackTimers();
      stopFallbackRecognition();
      stopAllVoiceSpeech();
      setVoiceState("THINKING");

      const currentPhase = fbPhaseRef.current;
      const nextHistory: BriefingTurnMessage[] = [
        ...fbHistoryRef.current,
        { role: "candidate" as const, text: cleaned }
      ].slice(-12);
      fbHistoryRef.current = nextHistory;

      const usedQa = fbQaTurnsRef.current;
      const nextQa = currentPhase === "QA" ? usedQa + 1 : usedQa;

      try {
        const res = await sendVoiceBriefingTurn(session.session_id, {
          phase: currentPhase,
          candidate_message: cleaned,
          elapsed_seconds: fbElapsedRef.current,
          qa_turns_used: usedQa,
          history: nextHistory.slice(-10)
        });
        if (!mountedRef.current || !openRef.current) return;

        fbPhaseRef.current = res.next_phase;
        fbQaTurnsRef.current = nextQa;
        setTimeWarning(res.time_warning);
        fbHistoryRef.current = [
          ...fbHistoryRef.current,
          { role: "host" as const, text: res.display_text }
        ].slice(-12);

        if (res.should_open_tab) {
          onOpenWorkspaceTab?.(res.should_open_tab);
        }
        const isDone = res.next_phase === "COMPLETED";
        if (isDone) completedOnboardingRef.current = true;
        fbBusyRef.current = false;
        fbSpeak(res.spoken_text, isDone);
      } catch {
        fbBusyRef.current = false;
        if (!mountedRef.current || !openRef.current) return;
        fbSpeak("Sorry, I missed that briefly — go ahead and ask again anytime.", false);
      }
    },
    [clearFallbackTimers, fbSpeak, onOpenWorkspaceTab, session.session_id, stopFallbackRecognition]
  );
  fbSubmitRef.current = fbSubmit;

  const fbStartListen = useCallback(() => {
    if (fbBusyRef.current || !openRef.current) return;
    clearFallbackTimers();
    stopAllVoiceSpeech();

    const SpeechRecCtor = getSpeechRecognitionCtor();
    if (!SpeechRecCtor) {
      micUnavailableRef.current = true;
      setVoiceState("MIC_BLOCKED");
      return;
    }

    try {
      stopFallbackRecognition();
      const rec = new SpeechRecCtor();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = "en-US";
      fbCapturedRef.current = "";

      const resetIdle = () => {
        if (fbIdleTimerRef.current !== null) window.clearTimeout(fbIdleTimerRef.current);
        fbIdleTimerRef.current = window.setTimeout(() => {
          const pending = fbCapturedRef.current.trim();
          fbCapturedRef.current = "";
          stopFallbackRecognition();
          if (pending && mountedRef.current) {
            void fbSubmitRef.current(pending);
          } else if (mountedRef.current) {
            setVoiceState("IDLE");
          }
        }, IDLE_LISTEN_TIMEOUT_MS);
      };

      const scheduleSend = () => {
        if (fbSilenceTimerRef.current !== null) window.clearTimeout(fbSilenceTimerRef.current);
        fbSilenceTimerRef.current = window.setTimeout(() => {
          const pending = fbCapturedRef.current.trim();
          if (pending && mountedRef.current) {
            fbCapturedRef.current = "";
            stopFallbackRecognition();
            void fbSubmitRef.current(pending);
          }
        }, AUTO_SEND_SILENCE_MS);
      };

      rec.onresult = (event: BrowserSpeechRecognitionEvent) => {
        if (!mountedRef.current || !openRef.current) return;
        let combined = "";
        for (let i = 0; i < event.results.length; i += 1) {
          combined += `${event.results[i][0]?.transcript ?? ""} `;
        }
        const trimmed = combined.trim();
        if (trimmed) {
          fbCapturedRef.current = trimmed;
          resetIdle();
          scheduleSend();
        }
      };

      rec.onerror = (ev) => {
        stopFallbackRecognition();
        if (!mountedRef.current) return;
        if (ev?.error === "not-allowed" || ev?.error === "service-not-allowed") {
          micUnavailableRef.current = true;
          setVoiceState("MIC_BLOCKED");
        } else {
          setVoiceState("IDLE");
        }
      };

      rec.onend = () => {
        if (!mountedRef.current) return;
        const pending = fbCapturedRef.current.trim();
        fbCapturedRef.current = "";
        if (pending && !fbBusyRef.current && openRef.current) {
          void fbSubmitRef.current(pending);
        } else if (!fbBusyRef.current) {
          setVoiceState((curr) => (curr === "LISTENING" ? "IDLE" : curr));
        }
      };

      fbRecRef.current = rec;
      rec.start();
      setVoiceState("LISTENING");
      resetIdle();
    } catch {
      stopFallbackRecognition();
      setVoiceState("IDLE");
    }
  }, [clearFallbackTimers, stopFallbackRecognition]);
  fbStartListenRef.current = fbStartListen;

  const activateFallbackMode = useCallback(
    (isCheckin: boolean) => {
      if (!mountedRef.current || !openRef.current) return;
      teardownGeminiLive();
      engineModeRef.current = "fallback";
      setEngineMode("fallback");
      warmupVoiceSynthesis();

      if (isCheckin) {
        fbPhaseRef.current = "QA";
        fbElapsedRef.current = 0;
        fbQaTurnsRef.current = 0;
        fbBudgetExpiredRef.current = false;
        const name = extractFirstName(session.candidate_name);
        fbSpeak(`I'm back, ${name} — go ahead with your question.`, false);
      } else {
        const greeting = buildInstantGreetingText(session, assessmentTitle);
        fbHistoryRef.current = [{ role: "host", text: greeting }];
        markSessionGreeted();
        fbSpeak(greeting, false);
      }
      signalHostReady();
    },
    [assessmentTitle, fbSpeak, markSessionGreeted, session, signalHostReady, teardownGeminiLive]
  );

  // --- Primary Engine: Real-Time Bidirectional Gemini Live (`gemini-4-live`) ---
  const startGeminiLiveSession = useCallback(
    async (isCheckin: boolean) => {
      teardownAll();
      if (!mountedRef.current || !openRef.current) return;

      engineModeRef.current = "live";
      setEngineMode("live");
      setVoiceState("CONNECTING");
      setAudioLevel(0);

      // 1. Prepare gapless 24kHz PCM player & verify browser audio isn't suspended by autoplay policy
      const player = new GeminiLiveAudioPlayer({
        onPlayingChange: (playing) => {
          isHostPlayingRef.current = playing;
          if (!mountedRef.current || !openRef.current) return;
          if (playing) {
            setVoiceState("SPEAKING");
          } else if (pendingCloseOnAudioEndRef.current) {
            pendingCloseOnAudioEndRef.current = false;
            completedOnboardingRef.current = true;
            window.setTimeout(() => {
              if (mountedRef.current && openRef.current) {
                teardownAll();
                onBriefingFinished?.();
                onClose();
              }
            }, 300);
          } else if (liveReadyRef.current) {
            setVoiceState(
              micUnavailableRef.current
                ? "MIC_BLOCKED"
                : micMutedRef.current
                ? "IDLE"
                : "LISTENING"
            );
          }
        },
        onLevel: (lvl) => {
          if (mountedRef.current && isHostPlayingRef.current) {
            setAudioLevel(lvl);
          }
        }
      });
      player.setMuted(speakerMutedRef.current);
      playerRef.current = player;

      const audioUnlocked = await player.ensureResumed();
      if (!mountedRef.current || !openRef.current) {
        player.close();
        return;
      }
      if (!audioUnlocked) {
        // Cold URL load without prior user click -> wait cleanly for 1 orb tap!
        player.close();
        playerRef.current = null;
        setVoiceState("TAP_TO_START");
        signalHostReady();
        return;
      }

      // 2. Open full-duplex WebSocket to Plane A Gemini Live Bridge
      const wsMode = isCheckin ? "resume" : "onboarding";
      const ws = new WebSocket(buildVoiceLiveWsUrl(session.session_id, wsMode));
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      const startMic = async () => {
        if (micMutedRef.current || !mountedRef.current || !openRef.current) return;
        const mic = new GeminiLiveMicStreamer({
          onPcmChunk: (pcmBuffer) => {
            if (ws.readyState === WebSocket.OPEN && liveReadyRef.current) {
              ws.send(pcmBuffer);
            }
          },
          onLevel: (lvl) => {
            if (mountedRef.current && !isHostPlayingRef.current) {
              setAudioLevel(lvl);
            }
          }
        });
        mic.setMuted(micMutedRef.current);
        micStreamerRef.current = mic;
        try {
          await mic.start();
          micUnavailableRef.current = false;
          if (mountedRef.current && !isHostPlayingRef.current && liveReadyRef.current) {
            setVoiceState("LISTENING");
          }
        } catch {
          micUnavailableRef.current = true;
          mic.stop();
          if (micStreamerRef.current === mic) micStreamerRef.current = null;
          if (mountedRef.current && !isHostPlayingRef.current) {
            setVoiceState("MIC_BLOCKED");
          }
        }
      };

      ws.onmessage = (event: MessageEvent) => {
        if (!mountedRef.current || !openRef.current) return;

        // Raw 24kHz PCM native human voice from Gemini Live
        if (event.data instanceof ArrayBuffer) {
          signalHostReady();
          player.enqueuePcm16(event.data, liveSampleRateRef.current);
          return;
        }

        if (typeof event.data === "string") {
          let msg: Record<string, unknown>;
          try {
            msg = JSON.parse(event.data) as Record<string, unknown>;
          } catch {
            return;
          }
          const kind = String(msg.type || "");
          if (kind === "ready") {
            liveReadyRef.current = true;
            markSessionGreeted();
            if (typeof msg.sample_rate === "number" && msg.sample_rate > 0) {
              liveSampleRateRef.current = msg.sample_rate;
            }
            void startMic();
          } else if (kind === "interrupted") {
            // TRUE Gemini Live voice barge-in -> flush speaker queue in <5ms!
            player.flush();
            if (!micUnavailableRef.current && !micMutedRef.current) {
              setVoiceState("LISTENING");
            }
          } else if (kind === "turn_complete") {
            if (!isHostPlayingRef.current) {
              setVoiceState(
                micUnavailableRef.current
                  ? "MIC_BLOCKED"
                  : micMutedRef.current
                  ? "IDLE"
                  : "LISTENING"
              );
            }
          } else if (kind === "focus_tab") {
            const tab = msg.tab;
            if (tab === "problem" || tab === "instructions" || tab === "voice") {
              onOpenWorkspaceTab?.(tab);
            }
          } else if (kind === "time_warning") {
            setTimeWarning(true);
          } else if (kind === "briefing_done") {
            completedOnboardingRef.current = true;
            if (isHostPlayingRef.current) {
              pendingCloseOnAudioEndRef.current = true;
            } else {
              window.setTimeout(() => {
                if (mountedRef.current && openRef.current) {
                  teardownAll();
                  onBriefingFinished?.();
                  onClose();
                }
              }, 350);
            }
          } else if (kind === "fallback") {
            activateFallbackMode(isCheckin);
          }
        }
      };

      ws.onerror = () => {
        if (!liveReadyRef.current && mountedRef.current && openRef.current) {
          activateFallbackMode(isCheckin);
        }
      };

      ws.onclose = () => {
        if (!mountedRef.current || !openRef.current) return;
        if (!liveReadyRef.current && engineModeRef.current === "live") {
          activateFallbackMode(isCheckin);
          return;
        }
        if (engineModeRef.current === "live") {
          teardownGeminiLive();
          setVoiceState("IDLE");
        }
      };
    },
    [
      activateFallbackMode,
      markSessionGreeted,
      onBriefingFinished,
      onClose,
      onOpenWorkspaceTab,
      session.session_id,
      signalHostReady,
      teardownAll,
      teardownGeminiLive
    ]
  );

  // Reset per session
  useEffect(() => {
    if (initializedSessionRef.current === session.session_id) return;
    initializedSessionRef.current = session.session_id;
    let alreadyGreeted = false;
    try {
      alreadyGreeted =
        window.sessionStorage.getItem(`codeflight_host_greeted_${session.session_id}`) === "1";
    } catch {
      alreadyGreeted = false;
    }
    completedOnboardingRef.current = alreadyGreeted;
    hasGreetedOnceRef.current = alreadyGreeted;
    readySignaledRef.current = false;
    hasUserMovedRef.current = false;
    micUnavailableRef.current = false;
    fbHistoryRef.current = [];
    fbPhaseRef.current = alreadyGreeted ? "QA" : "GREETING";
    fbElapsedRef.current = 0;
    fbQaTurnsRef.current = 0;
    fbBudgetExpiredRef.current = false;
    setElapsedSeconds(0);
    setTimeWarning(false);
    setMicMuted(false);
    micMutedRef.current = false;
    setSpeakerMuted(false);
    speakerMutedRef.current = false;
  }, [session.session_id]);

  // Open / close lifecycle — 0ms startup delay & ALWAYS resumes where left off once greeted!
  useEffect(() => {
    if (!open) {
      wasOpenRef.current = false;
      teardownAll();
      setVoiceState("IDLE");
      return;
    }
    if (wasOpenRef.current) return;
    wasOpenRef.current = true;

    const shouldResume = completedOnboardingRef.current || hasGreetedOnceRef.current;
    if (shouldResume) {
      setElapsedSeconds(0);
      setTimeWarning(false);
      fbElapsedRef.current = 0;
    }

    void startGeminiLiveSession(shouldResume);
  }, [open, startGeminiLiveSession, teardownAll]);

  // Briefing countdown timer
  useEffect(() => {
    if (!open || completedOnboardingRef.current) return;
    const id = window.setInterval(() => {
      setElapsedSeconds((prev) => {
        const next = Math.min(BRIEFING_BUDGET_SECONDS, prev + 1);
        fbElapsedRef.current = next;
        if (BRIEFING_BUDGET_SECONDS - next <= 60) {
          setTimeWarning(true);
        }
        return next;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [open]);

  // Fallback-mode 3-minute soft-cap expiry
  useEffect(() => {
    if (
      open &&
      engineMode === "fallback" &&
      elapsedSeconds >= BRIEFING_BUDGET_SECONDS &&
      !fbBusyRef.current &&
      !fbBudgetExpiredRef.current
    ) {
      fbBudgetExpiredRef.current = true;
      void fbSubmit("Let's start coding now");
    }
  }, [elapsedSeconds, engineMode, fbSubmit, open]);

  // Strict unmount cleanup
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      teardownAll();
    };
  }, [teardownAll]);

  // --- User Controls ---
  const handleOrbClick = () => {
    if (suppressNextClickRef.current) return;

    if (voiceState === "TAP_TO_START") {
      if (engineModeRef.current === "live") {
        void startGeminiLiveSession(completedOnboardingRef.current || hasGreetedOnceRef.current);
      } else if (fbPendingSpeechRef.current) {
        fbSpeak(fbPendingSpeechRef.current, fbCloseAfterRef.current);
      } else {
        fbStartListen();
      }
      return;
    }

    if (engineModeRef.current === "live") {
      // If Live session disconnected/idle -> reconnect seamlessly where we left off
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        void startGeminiLiveSession(completedOnboardingRef.current || hasGreetedOnceRef.current);
        return;
      }
      // Manual barge-in tap while Host is speaking -> flush playback immediately!
      if (isHostPlayingRef.current) {
        playerRef.current?.flush();
      }
      // Ensure mic is unmuted and active
      if (micMutedRef.current) {
        micMutedRef.current = false;
        setMicMuted(false);
        micStreamerRef.current?.setMuted(false);
      }
      setVoiceState(micUnavailableRef.current ? "MIC_BLOCKED" : "LISTENING");
      return;
    }

    // Fallback mode click
    if (voiceState === "THINKING") return;
    if (voiceState === "LISTENING") {
      const pending = fbCapturedRef.current.trim();
      fbCapturedRef.current = "";
      stopFallbackRecognition();
      if (pending) {
        void fbSubmit(pending);
      } else {
        setVoiceState("IDLE");
      }
    } else {
      micUnavailableRef.current = false;
      fbStartListen();
    }
  };

  const handleToggleMic = () => {
    if (suppressNextClickRef.current) return;
    if (engineModeRef.current === "live") {
      const next = !micMuted;
      setMicMuted(next);
      micMutedRef.current = next;
      micStreamerRef.current?.setMuted(next);
      if (!isHostPlayingRef.current && liveReadyRef.current) {
        setVoiceState(next ? "IDLE" : micUnavailableRef.current ? "MIC_BLOCKED" : "LISTENING");
      }
      return;
    }
    handleOrbClick();
  };

  const handleToggleSpeaker = () => {
    if (suppressNextClickRef.current) return;
    const next = !speakerMuted;
    setSpeakerMuted(next);
    speakerMutedRef.current = next;
    if (engineModeRef.current === "live") {
      playerRef.current?.setMuted(next);
    } else if (next) {
      stopAllVoiceSpeech();
      if (voiceState === "SPEAKING") setVoiceState("IDLE");
    } else if (fbPendingSpeechRef.current && voiceState === "IDLE") {
      fbSpeak(fbPendingSpeechRef.current, false);
    }
  };

  const handleStopAndDismiss = () => {
    if (suppressNextClickRef.current) return;
    teardownAll();
    completedOnboardingRef.current = true;
    onBriefingFinished?.();
    onClose();
  };

  if (!open) return null;

  const remainingSec = Math.max(0, BRIEFING_BUDGET_SECONDS - elapsedSeconds);
  const isWaveActive = voiceState === "SPEAKING" || voiceState === "LISTENING";
  const barMultipliers = [0.48, 0.85, 1.0, 0.78, 0.52];

  const statusLabel =
    voiceState === "CONNECTING"
      ? "Connecting..."
      : voiceState === "SPEAKING"
      ? engineMode === "live"
        ? "Live · Speaking"
        : "Speaking"
      : voiceState === "LISTENING"
      ? engineMode === "live"
        ? "Live · Listening"
        : "Listening..."
      : voiceState === "THINKING"
      ? "Thinking..."
      : voiceState === "TAP_TO_START"
      ? "Tap orb to start"
      : voiceState === "MIC_BLOCKED"
      ? "Mic off"
      : micMuted
      ? "Mic muted"
      : "Tap orb to talk";

  const barColor =
    voiceState === "LISTENING"
      ? "bg-emerald-400"
      : voiceState === "SPEAKING"
      ? "bg-indigo-400"
      : "bg-slate-500";

  const ringColor =
    voiceState === "LISTENING"
      ? "bg-emerald-400/35"
      : voiceState === "SPEAKING" || voiceState === "TAP_TO_START" || voiceState === "CONNECTING"
      ? "bg-indigo-500/40"
      : "bg-transparent";

  return (
    <>
      {/* Invisible pointer shield ONLY while actively dragging so Monaco/xterm never steal mouse */}
      {isDragging && <div className="fixed inset-0 z-40 cursor-grabbing select-none" />}

      <div
        ref={pillRef}
        role="region"
        aria-label="CodeFlight Live Voice Host"
        onPointerDown={handlePointerDownPill}
        style={{
          transform: `translate3d(${pos.x}px, ${pos.y}px, 0)`
        }}
        className={`fixed left-0 top-0 z-50 pointer-events-auto select-none touch-none ${
          isDragging ? "cursor-grabbing" : "cursor-grab"
        }`}
      >
        <div
          className={`flex items-center gap-2 pl-2 pr-2.5 py-2 rounded-full bg-slate-950/92 text-white border backdrop-blur-md transition-shadow ${
            isDragging
              ? "border-indigo-400/60 shadow-[0_18px_48px_rgba(79,70,229,0.45)] scale-[1.01]"
              : "border-white/15 shadow-[0_12px_36px_rgba(15,23,42,0.4)]"
          }`}
        >
          {/* Subtle Drag Grip Handle */}
          <span
            title="Drag anywhere to move"
            className="text-slate-500 hover:text-slate-300 flex items-center pl-0.5 shrink-0"
          >
            <GripVertical className="w-3.5 h-3.5" />
          </span>

          {/* Glowing CodeFlight Live Orb */}
          <button
            type="button"
            onClick={handleOrbClick}
            title={
              voiceState === "TAP_TO_START"
                ? "Tap to start CodeFlight Live Voice"
                : voiceState === "SPEAKING"
                ? "Just speak anytime to interrupt — or tap orb"
                : "CodeFlight Live Voice Host"
            }
            className="relative w-10 h-10 rounded-full bg-gradient-to-br from-slate-800 via-slate-900 to-indigo-950 border border-white/20 flex items-center justify-center shrink-0 hover:scale-105 active:scale-95 transition-transform cursor-pointer"
          >
            {(isWaveActive || voiceState === "TAP_TO_START" || voiceState === "CONNECTING") && (
              <span
                className={`absolute inset-0 rounded-full cf-orb-ring pointer-events-none ${ringColor}`}
              />
            )}
            <CodeFlightVoiceIcon className="relative w-5 h-5" />
          </button>

          {/* Voice-Amplitude-Reactive Equalizer + Minimal 1-Line Status (Zero Chat UI!) */}
          <button
            type="button"
            onClick={handleOrbClick}
            className="flex items-center gap-2.5 pr-1 text-left focus:outline-none cursor-pointer"
          >
            <div className="flex items-center gap-[3px] h-5 w-7 justify-center" aria-hidden="true">
              {barMultipliers.map((mult, i) => {
                const useRealLevel = engineMode === "live" && isWaveActive && audioLevel > 0.015;
                const dynamicHeightPx = useRealLevel
                  ? Math.max(4, Math.min(20, Math.round(4 + audioLevel * mult * 18)))
                  : isWaveActive
                  ? 16
                  : 4;
                return (
                  <span
                    key={i}
                    style={{
                      animationDelay: `${[0, 120, 240, 150, 60][i]}ms`,
                      height: `${dynamicHeightPx}px`
                    }}
                    className={`w-[3px] rounded-full transition-[height] duration-75 ${barColor} ${
                      isWaveActive && !useRealLevel ? "cf-voice-bar" : isWaveActive ? "" : "opacity-50"
                    }`}
                  />
                );
              })}
            </div>

            <div className="flex flex-col leading-tight min-w-[92px]">
              <span className="text-[11px] font-semibold text-white tracking-[-0.01em]">
                CodeFlight Host
              </span>
              <span
                className={`text-[10px] font-medium ${
                  voiceState === "LISTENING"
                    ? "text-emerald-300"
                    : voiceState === "SPEAKING"
                    ? "text-indigo-300"
                    : voiceState === "TAP_TO_START" || voiceState === "CONNECTING"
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

          {/* Compact Briefing Countdown (only during initial onboarding) */}
          {!completedOnboardingRef.current && (
            <span
              title="Briefing time remaining"
              className={`px-2 py-0.5 rounded-full font-mono text-[10px] font-semibold border shrink-0 ${
                timeWarning
                  ? "bg-amber-500/20 border-amber-400/40 text-amber-200"
                  : "bg-white/5 border-white/10 text-slate-300"
              }`}
            >
              {formatClock(remainingSec)}
            </span>
          )}

          <span className="h-5 w-px bg-white/10 shrink-0" />

          {/* Mic Mute/Unmute (Live) or Speak/Send (Fallback) */}
          <button
            type="button"
            onClick={handleToggleMic}
            disabled={voiceState === "THINKING" || voiceState === "CONNECTING"}
            title={
              micMuted
                ? "Unmute microphone"
                : voiceState === "LISTENING"
                ? "Mute microphone"
                : "Microphone"
            }
            className={`w-8 h-8 rounded-full flex items-center justify-center transition shrink-0 cursor-pointer disabled:opacity-40 ${
              voiceState === "LISTENING" && !micMuted
                ? "bg-emerald-500 hover:bg-emerald-400 text-slate-950 shadow-[0_0_12px_rgba(16,185,129,0.45)]"
                : "bg-white/10 hover:bg-white/20 text-white"
            }`}
          >
            {micMuted || voiceState === "MIC_BLOCKED" ? (
              <MicOff className="w-3.5 h-3.5 text-amber-300" />
            ) : (
              <Mic className="w-3.5 h-3.5" />
            )}
          </button>

          {/* Speaker Mute/Unmute */}
          {(engineMode === "live" || speechSynthSupported) && (
            <button
              type="button"
              onClick={handleToggleSpeaker}
              title={speakerMuted ? "Unmute Host audio" : "Mute Host audio"}
              className="w-8 h-8 rounded-full bg-white/10 hover:bg-white/20 text-slate-200 hover:text-white flex items-center justify-center transition shrink-0 cursor-pointer"
            >
              {speakerMuted ? (
                <VolumeX className="w-3.5 h-3.5 text-slate-400" />
              ) : (
                <Volume2 className="w-3.5 h-3.5" />
              )}
            </button>
          )}

          {/* Stop & Dismiss */}
          <button
            type="button"
            onClick={handleStopAndDismiss}
            title="Stop CodeFlight Voice Host"
            className="w-8 h-8 rounded-full bg-rose-500/20 hover:bg-rose-500 text-rose-300 hover:text-white border border-rose-400/30 flex items-center justify-center transition shrink-0 cursor-pointer"
          >
            <Square className="w-3 h-3 fill-current" />
          </button>
        </div>
      </div>
    </>
  );
};
