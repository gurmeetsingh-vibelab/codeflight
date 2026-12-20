import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileCode2,
  Loader2,
  MessageCircle,
  Mic,
  MicOff,
  PanelRightClose,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Volume2,
  VolumeX
} from "lucide-react";
import {
  CandidateVoiceQuestion,
  CandidateVoiceResponseItem,
  VoiceVivaDepth,
  getVoiceVivaQuestions,
  submitVoiceVivaResponse
} from "../../api/client";
import {
  GeminiLiveAudioPlayer,
  GeminiLiveMicStreamer,
  buildVoiceVivaLiveWsUrl
} from "../../utils/geminiLiveAudio";
import {
  BrowserSpeechRecognition,
  BrowserSpeechRecognitionEvent,
  getSpeechRecognitionCtor,
  isSpeechSynthesisSupported,
  speakTextChunked,
  stopAllVoiceSpeech
} from "../../utils/voiceSpeech";
import { CodeFlightVoiceIcon } from "./CodeFlightVoiceIcon";

export interface VoiceVivaPanelProps {
  sessionId: string;
  activeFile: string | null;
  isActiveTab?: boolean;
  candidateName?: string | null;
  onAnsweredCountChange?: (answered: number, total: number) => void;
  onCollapse?: () => void;
}

type VivaEngineMode = "live" | "manual";
type VivaLiveStatus =
  | "IDLE"
  | "CONNECTING"
  | "TAP_TO_START"
  | "SPEAKING"
  | "LISTENING"
  | "MIC_BLOCKED"
  | "COMPLETE";

function pickSupportedAudioMimeType(): string | undefined {
  if (
    typeof MediaRecorder === "undefined" ||
    typeof MediaRecorder.isTypeSupported !== "function"
  ) {
    return undefined;
  }
  const preferred = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
  return preferred.find((mime) => MediaRecorder.isTypeSupported(mime));
}

function filenameForMime(mimeType: string): string {
  const lower = mimeType.toLowerCase();
  if (lower.includes("mp4") || lower.includes("m4a")) return "viva-answer.m4a";
  if (lower.includes("ogg")) return "viva-answer.ogg";
  if (lower.includes("wav")) return "viva-answer.wav";
  return "viva-answer.webm";
}

function formatDuration(totalSeconds: number): string {
  const safe = Math.max(0, Math.round(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function categoryPillClass(category: string): string {
  const lower = category.toLowerCase();
  if (lower.includes("walkthrough") || lower.includes("reading")) {
    return "bg-indigo-50 text-indigo-700 border-indigo-200/80";
  }
  if (lower.includes("root") || lower.includes("bug") || lower.includes("diagnos")) {
    return "bg-amber-50 text-amber-700 border-amber-200/80";
  }
  if (lower.includes("arch") || lower.includes("design")) {
    return "bg-violet-50 text-violet-700 border-violet-200/80";
  }
  if (lower.includes("improv") || lower.includes("prod") || lower.includes("scale")) {
    return "bg-emerald-50 text-emerald-700 border-emerald-200/80";
  }
  return "bg-slate-100 text-slate-700 border-slate-200/80";
}

function formatDepthLabel(depth: VoiceVivaDepth): string {
  switch (depth) {
    case "CONCISE":
      return "Concise";
    case "DEEP_DIVE":
      return "Deep Dive";
    case "STANDARD":
    default:
      return "Standard";
  }
}

function formatFollowUpLimitLabel(maxFollowups: number): string {
  if (maxFollowups <= 0) return "No follow-ups";
  if (maxFollowups === 1) return "Max 1 follow-up";
  return `Up to ${maxFollowups} follow-ups`;
}

export const VoiceVivaPanel: React.FC<VoiceVivaPanelProps> = ({
  sessionId,
  activeFile,
  isActiveTab = true,
  onAnsweredCountChange,
  onCollapse
}) => {
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [enabled, setEnabled] = useState(true);
  const [voiceVivaDepth, setVoiceVivaDepth] = useState<VoiceVivaDepth>("STANDARD");
  const [maxFollowups, setMaxFollowups] = useState<number>(1);
  const [questions, setQuestions] = useState<CandidateVoiceQuestion[]>([]);
  const [responses, setResponses] = useState<CandidateVoiceResponseItem[]>([]);

  // Real-Time Gemini Live Viva state (primary engine, identical fluency to CodeFlight Voice Host!)
  const [engineMode, setEngineMode] = useState<VivaEngineMode>("live");
  const [liveStatus, setLiveStatus] = useState<VivaLiveStatus>("IDLE");
  const [activeLiveQuestionIndex, setActiveLiveQuestionIndex] = useState<number | null>(null);
  const [liveAudioLevel, setLiveAudioLevel] = useState<number>(0);
  const [liveMicMuted, setLiveMicMuted] = useState<boolean>(false);
  const [liveSpeakerMuted, setLiveSpeakerMuted] = useState<boolean>(false);
  const [liveCaption, setLiveCaption] = useState<string>("");
  const [liveSavingNotice, setLiveSavingNotice] = useState<string | null>(null);

  // Manual fallback recorder state (used cleanly when Live API is unconfigured or user switches to manual)
  const [selectedIndex, setSelectedIndex] = useState<number>(0);
  const [followUpPrompt, setFollowUpPrompt] = useState<string | null>(null);
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);
  const [isRecording, setIsRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [recordedBlob, setRecordedBlob] = useState<Blob | null>(null);
  const [recordedUrl, setRecordedUrl] = useState<string | null>(null);
  const [recordedFilename, setRecordedFilename] = useState<string>("viva-answer.webm");
  const [recordedDurationSec, setRecordedDurationSec] = useState<number>(0);
  const [transcriptText, setTranscriptText] = useState("");
  const [liveInterim, setLiveInterim] = useState("");
  const [micNote, setMicNote] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // Refs for clean async & WebSocket lifecycle
  const mountedRef = useRef(true);
  const isActiveTabRef = useRef(isActiveTab);
  isActiveTabRef.current = isActiveTab;
  const wsRef = useRef<WebSocket | null>(null);
  const playerRef = useRef<GeminiLiveAudioPlayer | null>(null);
  const micRef = useRef<GeminiLiveMicStreamer | null>(null);
  const liveReadyRef = useRef<boolean>(false);
  const liveSampleRateRef = useRef<number>(24000);
  const isPlayingRef = useRef<boolean>(false);
  const micMutedRef = useRef<boolean>(false);
  const speakerMutedRef = useRef<boolean>(false);
  const micUnavailableRef = useRef<boolean>(false);
  const userManuallyStoppedRef = useRef<boolean>(false);
  const autoConnectAttemptedRef = useRef<boolean>(false);

  // Manual recorder refs
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const recordStartMsRef = useRef<number>(0);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const baseTranscriptRef = useRef<string>("");
  const audioPreviewUrlRef = useRef<string | null>(null);
  const onAnsweredCountChangeRef = useRef(onAnsweredCountChange);
  onAnsweredCountChangeRef.current = onAnsweredCountChange;

  const speechSynthesisSupported = useMemo(() => isSpeechSynthesisSupported(), []);
  const speechRecognitionSupported = useMemo(() => Boolean(getSpeechRecognitionCtor()), []);

  const answeredIndices = useMemo(() => {
    const set = new Set<number>();
    for (const q of questions) {
      if (q.answered) set.add(q.index);
    }
    for (const r of responses) {
      set.add(r.question_index);
    }
    return set;
  }, [questions, responses]);

  const answeredCount = useMemo(() => {
    if (questions.length === 0) return 0;
    return questions.filter((q) => answeredIndices.has(q.index)).length;
  }, [answeredIndices, questions]);

  const responsesByQuestion = useMemo(() => {
    const map = new Map<number, CandidateVoiceResponseItem[]>();
    for (const r of responses) {
      const existing = map.get(r.question_index);
      if (existing) existing.push(r);
      else map.set(r.question_index, [r]);
    }
    return map;
  }, [responses]);

  useEffect(() => {
    if (!loading) {
      onAnsweredCountChangeRef.current?.(answeredCount, questions.length);
    }
  }, [answeredCount, loading, questions.length]);

  // --- Teardown Helpers ---
  const teardownLiveViva = useCallback((sendStop = true) => {
    liveReadyRef.current = false;
    isPlayingRef.current = false;

    const mic = micRef.current;
    micRef.current = null;
    if (mic) mic.stop();

    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      ws.onclose = null;
      if (sendStop && ws.readyState === WebSocket.OPEN) {
        try {
          ws.send(JSON.stringify({ type: "stop" }));
        } catch {
          // Ignore send errors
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
    if (player) player.close();

    if (mountedRef.current) {
      setLiveAudioLevel(0);
    }
  }, []);

  const stopManualSpeech = useCallback(() => {
    stopAllVoiceSpeech();
    if (mountedRef.current) setSpeakingKey(null);
  }, []);

  const stopManualRecognition = useCallback(() => {
    const rec = recognitionRef.current;
    recognitionRef.current = null;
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
    if (mountedRef.current) setLiveInterim("");
  }, []);

  const releaseAudioPreview = useCallback(() => {
    if (audioPreviewUrlRef.current) {
      URL.revokeObjectURL(audioPreviewUrlRef.current);
      audioPreviewUrlRef.current = null;
    }
  }, []);

  const teardownManualMedia = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    stopManualRecognition();

    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder && recorder.state !== "inactive") {
      recorder.ondataavailable = null;
      recorder.onstop = null;
      try {
        recorder.stop();
      } catch {
        // Ignore
      }
    }

    const stream = streamRef.current;
    streamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore
        }
      }
    }
  }, [stopManualRecognition]);

  const clearDraftRecording = useCallback(() => {
    releaseAudioPreview();
    setRecordedBlob(null);
    setRecordedUrl(null);
    setRecordedDurationSec(0);
    setRecordingSeconds(0);
    setLiveInterim("");
    setSubmitError(null);
  }, [releaseAudioPreview]);

  // --- Load Viva Questions from Plane A ---
  const loadQuestions = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const payload = await getVoiceVivaQuestions(sessionId);
      if (!mountedRef.current) return;
      setEnabled(payload.enabled);
      setVoiceVivaDepth(payload.voice_viva_depth ?? "STANDARD");
      setMaxFollowups(
        typeof payload.voice_viva_max_followups === "number"
          ? Math.max(0, Math.min(3, Math.floor(payload.voice_viva_max_followups)))
          : 1
      );
      setQuestions(payload.questions);
      setResponses(payload.responses);

      if (payload.questions.length > 0) {
        const firstUnanswered = payload.questions.find(
          (q) => !q.answered && !payload.responses.some((r) => r.question_index === q.index)
        );
        setSelectedIndex(firstUnanswered ? firstUnanswered.index : payload.questions[0].index);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load Voice Viva questions.");
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    teardownLiveViva(true);
    teardownManualMedia();
    stopManualSpeech();
    clearDraftRecording();
    userManuallyStoppedRef.current = false;
    autoConnectAttemptedRef.current = false;
    setActiveLiveQuestionIndex(null);
    setLiveStatus("IDLE");
    setLiveCaption("");
    setLiveSavingNotice(null);
    setFollowUpPrompt(null);
    setTranscriptText("");
    setMicNote(null);
    void loadQuestions();
  }, [clearDraftRecording, loadQuestions, stopManualSpeech, teardownLiveViva, teardownManualMedia]);

  // --- Start Real-Time Gemini Live Viva Interviewer ---
  const startLiveVivaSession = useCallback(async () => {
    teardownLiveViva(true);
    teardownManualMedia();
    stopManualSpeech();
    if (!mountedRef.current || !isActiveTabRef.current) return;

    userManuallyStoppedRef.current = false;
    setEngineMode("live");
    setLiveStatus("CONNECTING");
    setLiveCaption("");
    setLiveSavingNotice(null);

    const player = new GeminiLiveAudioPlayer({
      onPlayingChange: (playing) => {
        isPlayingRef.current = playing;
        if (!mountedRef.current || !isActiveTabRef.current) return;
        if (playing) {
          setLiveStatus("SPEAKING");
        } else if (liveReadyRef.current) {
          setLiveStatus(
            micUnavailableRef.current
              ? "MIC_BLOCKED"
              : micMutedRef.current
              ? "IDLE"
              : "LISTENING"
          );
        }
      },
      onLevel: (lvl) => {
        if (mountedRef.current && isPlayingRef.current) {
          setLiveAudioLevel(lvl);
        }
      }
    });
    player.setMuted(speakerMutedRef.current);
    playerRef.current = player;

    const unlocked = await player.ensureResumed();
    if (!mountedRef.current || !isActiveTabRef.current) {
      player.close();
      return;
    }
    if (!unlocked) {
      player.close();
      playerRef.current = null;
      setLiveStatus("TAP_TO_START");
      return;
    }

    const ws = new WebSocket(buildVoiceVivaLiveWsUrl(sessionId));
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    const startMic = async () => {
      if (micMutedRef.current || !mountedRef.current || !isActiveTabRef.current) return;
      const mic = new GeminiLiveMicStreamer({
        onPcmChunk: (pcm) => {
          if (ws.readyState === WebSocket.OPEN && liveReadyRef.current) {
            ws.send(pcm);
          }
        },
        onLevel: (lvl) => {
          if (mountedRef.current && !isPlayingRef.current) {
            setLiveAudioLevel(lvl);
          }
        }
      });
      mic.setMuted(micMutedRef.current);
      micRef.current = mic;
      try {
        await mic.start();
        micUnavailableRef.current = false;
        if (mountedRef.current && !isPlayingRef.current && liveReadyRef.current) {
          setLiveStatus("LISTENING");
        }
      } catch {
        micUnavailableRef.current = true;
        mic.stop();
        if (micRef.current === mic) micRef.current = null;
        if (mountedRef.current && !isPlayingRef.current) {
          setLiveStatus("MIC_BLOCKED");
        }
      }
    };

    ws.onmessage = (event: MessageEvent) => {
      if (!mountedRef.current || !isActiveTabRef.current) return;

      // Full-fidelity 24kHz native Gemini Live audio (never truncates mid-sentence!)
      if (event.data instanceof ArrayBuffer) {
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
          if (typeof msg.sample_rate === "number" && msg.sample_rate > 0) {
            liveSampleRateRef.current = msg.sample_rate;
          }
          void startMic();
        } else if (kind === "active_question") {
          const qIdx = typeof msg.question_index === "number" ? msg.question_index : 0;
          setActiveLiveQuestionIndex(qIdx);
          setSelectedIndex(qIdx);
          setLiveCaption("");
        } else if (kind === "candidate_transcript" && typeof msg.text === "string") {
          const piece = msg.text.trim();
          if (piece) {
            setLiveCaption((prev) => `${prev} ${piece}`.trim().slice(-220));
          }
        } else if (kind === "interrupted") {
          player.flush();
          if (!micUnavailableRef.current && !micMutedRef.current) {
            setLiveStatus("LISTENING");
          }
        } else if (kind === "turn_complete") {
          if (!isPlayingRef.current) {
            setLiveStatus(
              micUnavailableRef.current
                ? "MIC_BLOCKED"
                : micMutedRef.current
                ? "IDLE"
                : "LISTENING"
            );
          }
        } else if (kind === "response_saved") {
          const item = msg.item as CandidateVoiceResponseItem | undefined;
          if (item && item.response_id) {
            setResponses((prev) =>
              prev.some((r) => r.response_id === item.response_id) ? prev : [...prev, item]
            );
            setQuestions((prev) =>
              prev.map((q) => (q.index === item.question_index ? { ...q, answered: true } : q))
            );
            setLiveSavingNotice(`Saved Question ${item.question_index + 1} audio & transcript`);
            window.setTimeout(() => {
              if (mountedRef.current) setLiveSavingNotice(null);
            }, 3000);
          }
        } else if (kind === "viva_complete") {
          setLiveStatus("COMPLETE");
          setActiveLiveQuestionIndex(null);
          setLiveSavingNotice("All Viva responses recorded & evaluated!");
        } else if (kind === "fallback") {
          teardownLiveViva(false);
          setEngineMode("manual");
          setLiveStatus("IDLE");
        }
      }
    };

    ws.onerror = () => {
      if (!liveReadyRef.current && mountedRef.current) {
        teardownLiveViva(false);
        setEngineMode("manual");
        setLiveStatus("IDLE");
      }
    };

    ws.onclose = () => {
      if (!mountedRef.current) return;
      if (!liveReadyRef.current) {
        teardownLiveViva(false);
        setEngineMode("manual");
        setLiveStatus("IDLE");
        return;
      }
      teardownLiveViva(false);
      setLiveStatus((curr) => (curr === "COMPLETE" ? "COMPLETE" : "IDLE"));
    };
  }, [sessionId, stopManualSpeech, teardownLiveViva, teardownManualMedia]);

  // Auto-start Real-Time Live Viva ONLY when candidate actually opens the Voice Viva tab!
  useEffect(() => {
    if (!isActiveTab) {
      teardownLiveViva(true);
      stopManualSpeech();
      autoConnectAttemptedRef.current = false;
      setLiveStatus("IDLE");
      return;
    }

    if (
      !loading &&
      enabled &&
      questions.length > 0 &&
      engineMode === "live" &&
      !userManuallyStoppedRef.current &&
      !autoConnectAttemptedRef.current &&
      !wsRef.current
    ) {
      autoConnectAttemptedRef.current = true;
      const timer = window.setTimeout(() => {
        if (mountedRef.current && isActiveTabRef.current) {
          void startLiveVivaSession();
        }
      }, 120);
      return () => window.clearTimeout(timer);
    }
  }, [
    enabled,
    engineMode,
    isActiveTab,
    loading,
    questions.length,
    startLiveVivaSession,
    stopManualSpeech,
    teardownLiveViva
  ]);

  // Strict unmount cleanup
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      teardownLiveViva(true);
      teardownManualMedia();
      stopAllVoiceSpeech();
      releaseAudioPreview();
    };
  }, [releaseAudioPreview, teardownLiveViva, teardownManualMedia]);

  // --- Live Controls ---
  const handleJumpLiveQuestion = (qIndex: number) => {
    setSelectedIndex(qIndex);
    setActiveLiveQuestionIndex(qIndex);
    setLiveCaption("");
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && liveReadyRef.current) {
      playerRef.current?.flush();
      ws.send(JSON.stringify({ type: "jump_question", question_index: qIndex }));
    } else if (engineMode === "live") {
      void startLiveVivaSession();
    }
  };

  const handleStopAndSaveLiveViva = () => {
    userManuallyStoppedRef.current = true;
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && liveReadyRef.current) {
      try {
        ws.send(JSON.stringify({ type: "finish_now" }));
      } catch {
        // Ignore
      }
      window.setTimeout(() => {
        if (mountedRef.current) {
          teardownLiveViva(false);
          setLiveStatus("IDLE");
        }
      }, 450);
    } else {
      teardownLiveViva(true);
      setLiveStatus("IDLE");
    }
  };

  const handleToggleLiveMic = () => {
    const next = !liveMicMuted;
    setLiveMicMuted(next);
    micMutedRef.current = next;
    micRef.current?.setMuted(next);
    if (!isPlayingRef.current && liveReadyRef.current) {
      setLiveStatus(next ? "IDLE" : micUnavailableRef.current ? "MIC_BLOCKED" : "LISTENING");
    }
  };

  const handleToggleLiveSpeaker = () => {
    const next = !liveSpeakerMuted;
    setLiveSpeakerMuted(next);
    speakerMutedRef.current = next;
    playerRef.current?.setMuted(next);
  };

  // --- Manual Fallback Handlers (used only if Gemini Live API is unconfigured) ---
  const activeManualQuestion = useMemo(
    () => questions.find((q) => q.index === selectedIndex) ?? questions[0] ?? null,
    [questions, selectedIndex]
  );

  const handleManualReadAloud = (key: string, text: string) => {
    if (!speechSynthesisSupported) return;
    if (speakingKey === key) {
      stopManualSpeech();
      return;
    }
    setSpeakingKey(key);
    speakTextChunked(text, {
      onEnd: () => mountedRef.current && setSpeakingKey(null),
      onBlockedOrError: () => mountedRef.current && setSpeakingKey(null)
    });
  };

  const handleStartManualRecording = async () => {
    if (isRecording || submitting) return;
    stopManualSpeech();
    setMicNote(null);
    setSubmitError(null);
    clearDraftRecording();

    if (
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== "function" ||
      typeof MediaRecorder === "undefined"
    ) {
      setMicNote("Microphone recording unavailable. Type your explanation below to submit.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mountedRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const preferredMime = pickSupportedAudioMimeType();
      const recorder = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);

      streamRef.current = stream;
      recorderRef.current = recorder;
      chunksRef.current = [];
      recordStartMsRef.current = Date.now();
      baseTranscriptRef.current = transcriptText.trim();

      recorder.ondataavailable = (ev: BlobEvent) => {
        if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
      };

      recorder.onstop = () => {
        const elapsed = Math.max(1, Math.round((Date.now() - recordStartMsRef.current) / 1000));
        const mime = recorder.mimeType || preferredMime || "audio/webm";
        const blob = new Blob(chunksRef.current, { type: mime });
        stream.getTracks().forEach((t) => t.stop());
        if (streamRef.current === stream) streamRef.current = null;
        if (recorderRef.current === recorder) recorderRef.current = null;
        if (!mountedRef.current) return;
        if (blob.size > 0) {
          releaseAudioPreview();
          const url = URL.createObjectURL(blob);
          audioPreviewUrlRef.current = url;
          setRecordedBlob(blob);
          setRecordedUrl(url);
          setRecordedFilename(filenameForMime(mime));
          setRecordedDurationSec(elapsed);
        }
        setIsRecording(false);
      };

      recorder.start(250);
      setIsRecording(true);
      setRecordingSeconds(0);
      timerRef.current = window.setInterval(() => {
        if (mountedRef.current) {
          setRecordingSeconds(Math.floor((Date.now() - recordStartMsRef.current) / 1000));
        }
      }, 500);

      const SpeechRecCtor = getSpeechRecognitionCtor();
      if (SpeechRecCtor) {
        try {
          const rec = new SpeechRecCtor();
          rec.continuous = true;
          rec.interimResults = true;
          rec.lang = "en-US";
          rec.onresult = (ev: BrowserSpeechRecognitionEvent) => {
            if (!mountedRef.current) return;
            let finalPart = "";
            let interimPart = "";
            for (let i = 0; i < ev.results.length; i += 1) {
              const r = ev.results[i];
              if (r.isFinal) finalPart += `${r[0]?.transcript ?? ""} `;
              else interimPart += r[0]?.transcript ?? "";
            }
            if (finalPart.trim()) {
              setTranscriptText([baseTranscriptRef.current, finalPart.trim()].filter(Boolean).join(" "));
            }
            setLiveInterim(interimPart.trim());
          };
          rec.onerror = () => mountedRef.current && setLiveInterim("");
          rec.onend = () => mountedRef.current && setLiveInterim("");
          recognitionRef.current = rec;
          rec.start();
        } catch {
          // Ignore STT errors
        }
      }
    } catch {
      teardownManualMedia();
      if (mountedRef.current) {
        setMicNote("Could not access microphone. You can type your explanation below and submit.");
        setIsRecording(false);
      }
    }
  };

  const handleStopManualRecording = () => {
    if (!isRecording) return;
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    stopManualRecognition();
    const rec = recorderRef.current;
    if (rec && rec.state !== "inactive") {
      try {
        rec.stop();
      } catch {
        teardownManualMedia();
        setIsRecording(false);
      }
    } else {
      teardownManualMedia();
      setIsRecording(false);
    }
  };

  const handleSubmitManualAnswer = async () => {
    if (!activeManualQuestion || isRecording || submitting) return;
    const trimmed = transcriptText.trim();
    if (!recordedBlob && !trimmed) return;
    const prompt = followUpPrompt ?? activeManualQuestion.question;
    const dur = recordedBlob
      ? Math.max(1, recordedDurationSec || recordingSeconds)
      : Math.max(1, Math.round(trimmed.split(/\s+/).length / 2.5));

    setSubmitting(true);
    setSubmitError(null);
    stopManualSpeech();
    try {
      const res = await submitVoiceVivaResponse(sessionId, {
        question_index: activeManualQuestion.index,
        question_text: prompt,
        transcript_hint: trimmed,
        duration_seconds: dur,
        audio: recordedBlob,
        audio_filename: recordedBlob ? recordedFilename : undefined,
        is_follow_up: Boolean(followUpPrompt)
      });
      if (!mountedRef.current) return;
      const item: CandidateVoiceResponseItem = {
        response_id: res.response_id,
        question_index: res.question_index,
        question_text: prompt,
        transcript: res.transcript,
        duration_seconds: res.duration_seconds,
        has_audio: res.has_audio,
        ai_follow_up_question: res.follow_up_limit_reached ? "" : res.ai_follow_up_question,
        submitted_at: new Date().toISOString(),
        is_follow_up: res.is_follow_up,
        followup_number: res.followup_number,
        follow_up_limit_reached: res.follow_up_limit_reached
      };
      setResponses((prev) => [...prev, item]);
      setQuestions((prev) =>
        prev.map((q) => (q.index === activeManualQuestion.index ? { ...q, answered: true } : q))
      );
      setFollowUpPrompt(null);
      setTranscriptText("");
      clearDraftRecording();
    } catch (err) {
      if (mountedRef.current) {
        setSubmitError(err instanceof Error ? err.message : "Failed to submit answer.");
      }
    } finally {
      if (mountedRef.current) setSubmitting(false);
    }
  };

  const progressPct =
    questions.length > 0 ? Math.min(100, Math.round((answeredCount / questions.length) * 100)) : 0;

  const nextUnansweredIndex = useMemo(() => {
    const startAfter = activeLiveQuestionIndex ?? -1;
    const after = questions.find((q) => q.index > startAfter && !answeredIndices.has(q.index));
    if (after) return after.index;
    const any = questions.find((q) => !answeredIndices.has(q.index));
    return any ? any.index : null;
  }, [activeLiveQuestionIndex, answeredIndices, questions]);

  const isLiveWaveActive = liveStatus === "SPEAKING" || liveStatus === "LISTENING";
  const isLiveConnected =
    liveStatus === "SPEAKING" ||
    liveStatus === "LISTENING" ||
    liveStatus === "CONNECTING" ||
    liveStatus === "MIC_BLOCKED";

  const liveStatusText =
    liveStatus === "CONNECTING"
      ? "Connecting to Live Interviewer..."
      : liveStatus === "SPEAKING"
      ? "Live · Interviewer Speaking"
      : liveStatus === "LISTENING"
      ? "Live · Listening to your answer"
      : liveStatus === "TAP_TO_START"
      ? "Tap orb to start Live Viva"
      : liveStatus === "MIC_BLOCKED"
      ? "Mic permission needed"
      : liveStatus === "COMPLETE"
      ? "Viva Complete · Responses Saved"
      : "Live Viva Paused";

  return (
    <div className="h-full flex flex-col bg-white text-xs min-h-0">
      {/* Optional standalone header */}
      {onCollapse && (
        <div className="h-9 px-3 border-b border-slate-200 bg-slate-50/80 flex items-center justify-between gap-2 shrink-0 select-none">
          <div className="flex items-center gap-1.5 min-w-0">
            <Mic className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
            <span className="font-semibold text-slate-900 tracking-[-0.01em] truncate">
              Voice Viva
            </span>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {questions.length > 0 && (
              <span className="px-1.5 py-0.5 rounded-md bg-slate-100 border border-slate-200 text-slate-600 font-mono text-[10px] font-medium">
                {answeredCount}/{questions.length}
              </span>
            )}
            <button
              type="button"
              title="Collapse Voice Viva"
              onClick={onCollapse}
              className="p-1 rounded-md hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition"
            >
              <PanelRightClose className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Compact Progress Strip */}
      <div className="px-3.5 py-2.5 border-b border-slate-200/90 bg-white shrink-0 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="text-[11px] font-semibold text-slate-800">
              Live Oral Code Viva
            </span>
            {activeFile && (
              <span
                title={`Viewing ${activeFile}`}
                className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-500 font-mono text-[10px] inline-flex items-center gap-1 truncate max-w-[120px]"
              >
                <FileCode2 className="w-2.5 h-2.5 shrink-0" />
                <span className="truncate">{activeFile.split("/").pop()}</span>
              </span>
            )}
          </div>
          <span className="text-[11px] font-mono font-medium text-slate-600 shrink-0">
            {answeredCount}/{questions.length} Recorded
          </span>
        </div>

        {!loading && enabled && (
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50/80 border border-indigo-200/70 text-indigo-700 text-[10px] font-medium">
              <Sparkles className="w-2.5 h-2.5 shrink-0" />
              <span>
                {formatDepthLabel(voiceVivaDepth)} · {formatFollowUpLimitLabel(maxFollowups)}
              </span>
            </span>

            <button
              type="button"
              onClick={() => {
                if (engineMode === "live") {
                  teardownLiveViva(true);
                  userManuallyStoppedRef.current = true;
                  setEngineMode("manual");
                  setLiveStatus("IDLE");
                } else {
                  setEngineMode("live");
                  void startLiveVivaSession();
                }
              }}
              className="text-[10px] font-medium text-slate-500 hover:text-indigo-600 underline transition"
            >
              {engineMode === "live" ? "Switch to manual recorder" : "Switch to Live Voice"}
            </button>
          </div>
        )}

        <div className="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
          <div
            className="h-full rounded-full bg-emerald-500 transition-all duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </div>

      {/* Main Scrollable Body */}
      <div className="flex-1 overflow-y-auto px-3.5 py-3.5 space-y-3.5 bg-[#fafbfc]">
        {loading ? (
          <div className="py-12 text-center text-[11px] text-slate-400 flex flex-col items-center gap-2">
            <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
            <span>Loading Voice Viva questions...</span>
          </div>
        ) : loadError ? (
          <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 space-y-2">
            <div className="flex items-center gap-1.5 font-semibold text-[11px]">
              <AlertCircle className="w-3.5 h-3.5 shrink-0" />
              <span>Unable to load Voice Viva</span>
            </div>
            <p className="text-[11px] leading-relaxed">{loadError}</p>
            <button
              type="button"
              onClick={() => void loadQuestions()}
              className="px-2.5 py-1 rounded-lg bg-white border border-rose-200 hover:bg-rose-100 text-rose-700 text-[11px] font-medium transition"
            >
              Retry
            </button>
          </div>
        ) : !enabled || questions.length === 0 ? (
          <div className="p-4 rounded-xl bg-white border border-slate-200 text-center space-y-1.5">
            <MicOff className="w-5 h-5 text-slate-300 mx-auto" />
            <div className="font-semibold text-slate-700">Voice Viva Not Active</div>
            <p className="text-[11px] text-slate-500 leading-relaxed">
              No oral explanation questions are configured for this session.
            </p>
          </div>
        ) : engineMode === "live" ? (
          <>
            {/* REAL-TIME GEMINI LIVE VIVA INTERVIEWER CONSOLE */}
            <div className="rounded-2xl bg-slate-950 text-white border border-white/10 shadow-[0_10px_28px_rgba(15,23,42,0.22)] p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2.5">
                <div className="flex items-center gap-2.5 min-w-0">
                  <button
                    type="button"
                    onClick={() => {
                      if (!isLiveConnected) {
                        void startLiveVivaSession();
                      } else if (isPlayingRef.current) {
                        playerRef.current?.flush();
                      }
                    }}
                    title={
                      isLiveConnected
                        ? "Live Gemini Technical Interviewer (speak anytime to respond)"
                        : "Start Live Voice Viva"
                    }
                    className="relative w-10 h-10 rounded-full bg-gradient-to-br from-slate-800 via-slate-900 to-indigo-950 border border-white/20 flex items-center justify-center shrink-0 hover:scale-105 transition-transform"
                  >
                    {(isLiveWaveActive ||
                      liveStatus === "CONNECTING" ||
                      liveStatus === "TAP_TO_START") && (
                      <span
                        className={`absolute inset-0 rounded-full cf-orb-ring pointer-events-none ${
                          liveStatus === "LISTENING" ? "bg-emerald-400/35" : "bg-indigo-500/40"
                        }`}
                      />
                    )}
                    <CodeFlightVoiceIcon className="relative w-5 h-5" />
                  </button>

                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-white truncate">
                        Technical Interviewer
                      </span>
                      <div className="flex items-center gap-[2.5px] h-4" aria-hidden="true">
                        {[0.5, 0.85, 1, 0.78, 0.52].map((mult, i) => {
                          const useReal = isLiveWaveActive && liveAudioLevel > 0.015;
                          const hPx = useReal
                            ? Math.max(3, Math.min(16, Math.round(3 + liveAudioLevel * mult * 15)))
                            : isLiveWaveActive
                            ? 13
                            : 3;
                          return (
                            <span
                              key={i}
                              style={{
                                animationDelay: `${[0, 120, 240, 150, 60][i]}ms`,
                                height: `${hPx}px`
                              }}
                              className={`w-[2.5px] rounded-full transition-[height] duration-75 ${
                                liveStatus === "LISTENING"
                                  ? "bg-emerald-400"
                                  : liveStatus === "SPEAKING"
                                  ? "bg-indigo-400"
                                  : "bg-slate-600"
                              } ${isLiveWaveActive && !useReal ? "cf-voice-bar" : ""}`}
                            />
                          );
                        })}
                      </div>
                    </div>
                    <div
                      className={`text-[10.5px] font-medium truncate ${
                        liveStatus === "LISTENING"
                          ? "text-emerald-300"
                          : liveStatus === "SPEAKING"
                          ? "text-indigo-300"
                          : liveStatus === "COMPLETE"
                          ? "text-emerald-300"
                          : liveStatus === "MIC_BLOCKED"
                          ? "text-amber-300"
                          : "text-slate-300"
                      }`}
                    >
                      {liveStatusText}
                    </div>
                  </div>
                </div>

                {/* Live Audio Controls */}
                <div className="flex items-center gap-1.5 shrink-0">
                  {isLiveConnected ? (
                    <>
                      <button
                        type="button"
                        onClick={handleToggleLiveMic}
                        title={liveMicMuted ? "Unmute mic" : "Mute mic"}
                        className={`w-7 h-7 rounded-full flex items-center justify-center transition ${
                          liveStatus === "LISTENING" && !liveMicMuted
                            ? "bg-emerald-500 text-slate-950"
                            : "bg-white/10 hover:bg-white/20 text-white"
                        }`}
                      >
                        {liveMicMuted || liveStatus === "MIC_BLOCKED" ? (
                          <MicOff className="w-3.5 h-3.5 text-amber-300" />
                        ) : (
                          <Mic className="w-3.5 h-3.5" />
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={handleToggleLiveSpeaker}
                        title={liveSpeakerMuted ? "Unmute interviewer" : "Mute interviewer"}
                        className="w-7 h-7 rounded-full bg-white/10 hover:bg-white/20 text-slate-200 flex items-center justify-center transition"
                      >
                        {liveSpeakerMuted ? (
                          <VolumeX className="w-3.5 h-3.5 text-slate-400" />
                        ) : (
                          <Volume2 className="w-3.5 h-3.5" />
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={handleStopAndSaveLiveViva}
                        title="Stop & save current Viva answer"
                        className="w-7 h-7 rounded-full bg-rose-500/20 hover:bg-rose-500 text-rose-300 hover:text-white border border-rose-400/30 flex items-center justify-center transition"
                      >
                        <Square className="w-2.5 h-2.5 fill-current" />
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void startLiveVivaSession()}
                      className="px-3 py-1.5 rounded-full bg-indigo-500 hover:bg-indigo-400 text-white text-[11px] font-semibold inline-flex items-center gap-1.5 shadow-sm transition"
                    >
                      <Play className="w-3 h-3 fill-current" />
                      <span>
                        {liveStatus === "COMPLETE" ? "Resume Viva" : "Start Live Viva"}
                      </span>
                    </button>
                  )}
                </div>
              </div>

              {liveCaption && (
                <div className="px-2.5 py-1.5 rounded-xl bg-white/5 border border-white/10 text-[11px] text-emerald-200/95 italic leading-relaxed">
                  &ldquo;{liveCaption}&rdquo;
                </div>
              )}

              {liveSavingNotice && (
                <div className="px-2.5 py-1.5 rounded-xl bg-emerald-500/15 border border-emerald-400/30 text-[11px] text-emerald-200 font-medium inline-flex items-center gap-1.5 w-full">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                  <span>{liveSavingNotice}</span>
                </div>
              )}

              {isLiveConnected && nextUnansweredIndex !== null && (
                <div className="flex items-center justify-between gap-2 pt-0.5">
                  <span className="text-[10px] text-slate-400">
                    Speak naturally — answers record &amp; save automatically.
                  </span>
                  <button
                    type="button"
                    onClick={() => handleJumpLiveQuestion(nextUnansweredIndex)}
                    className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-white text-[10.5px] font-semibold inline-flex items-center gap-1 shrink-0 transition"
                  >
                    <span>Next: Q{nextUnansweredIndex + 1}</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                </div>
              )}
            </div>

            {/* FULL WRITTEN VIVA QUESTIONS (Synced live with Interviewer voice!) */}
            <div className="space-y-2">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-0.5">
                Viva Questions (Written &amp; Spoken Live)
              </div>

              {questions.map((q) => {
                const isAsking = activeLiveQuestionIndex === q.index;
                const isAnswered = answeredIndices.has(q.index);
                const qResps = responsesByQuestion.get(q.index) ?? [];
                const latestResp = qResps[qResps.length - 1];

                return (
                  <div
                    key={q.index}
                    className={`rounded-2xl border p-3.5 space-y-2.5 transition ${
                      isAsking
                        ? "bg-white border-indigo-400 ring-2 ring-indigo-500/15 shadow-[0_4px_14px_rgba(79,70,229,0.1)]"
                        : isAnswered
                        ? "bg-white border-emerald-200/90"
                        : "bg-white/90 border-slate-200/90 hover:border-slate-300"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="font-mono text-[10px] font-bold text-slate-500">
                          Q{q.index + 1}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded-md border text-[10px] font-medium truncate ${categoryPillClass(
                            q.category
                          )}`}
                        >
                          {q.category}
                        </span>
                        {isAsking && (
                          <span className="px-2 py-0.5 rounded-full bg-indigo-600 text-white text-[10px] font-semibold inline-flex items-center gap-1">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-300 animate-pulse" />
                            <span>Active Now</span>
                          </span>
                        )}
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        {isAnswered && (
                          <span className="px-1.5 py-0.5 rounded-md bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-semibold inline-flex items-center gap-1">
                            <CheckCircle2 className="w-3 h-3" />
                            <span>Recorded</span>
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => handleJumpLiveQuestion(q.index)}
                          className="px-2 py-0.5 rounded-md bg-slate-100 hover:bg-indigo-600 hover:text-white text-slate-700 text-[10px] font-semibold transition"
                        >
                          {isAsking ? "Repeat" : "Ask Now"}
                        </button>
                      </div>
                    </div>

                    {/* Full written question text (never truncated!) */}
                    <p className="text-[12.5px] font-medium text-slate-900 leading-relaxed">
                      {q.question}
                    </p>

                    {latestResp && (
                      <div className="rounded-xl bg-slate-50 border border-slate-200/80 px-2.5 py-2 space-y-1">
                        <div className="flex items-center justify-between text-[10px] text-slate-400 font-semibold uppercase tracking-wider">
                          <span>Recorded Spoken Summary</span>
                          <span className="font-mono">{formatDuration(latestResp.duration_seconds)}</span>
                        </div>
                        <p className="text-[11px] text-slate-600 leading-relaxed">
                          {latestResp.transcript || "Spoken WAV audio recorded for evaluation."}
                        </p>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </>
        ) : (
          /* MANUAL RECORDER FALLBACK (offline / no Live API key) */
          <>
            <div className="space-y-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-0.5">
                Questions (Manual Recorder Mode)
              </div>
              {questions.map((q) => {
                const isSelected = activeManualQuestion?.index === q.index;
                const isAnswered = answeredIndices.has(q.index);
                return (
                  <button
                    key={q.index}
                    type="button"
                    disabled={isRecording || submitting}
                    onClick={() => {
                      stopManualSpeech();
                      setSelectedIndex(q.index);
                      setFollowUpPrompt(null);
                      clearDraftRecording();
                      setTranscriptText("");
                    }}
                    className={`w-full text-left px-3 py-2.5 rounded-xl border transition ${
                      isSelected
                        ? "bg-white border-indigo-400 ring-1 ring-indigo-500/15"
                        : "bg-white/80 border-slate-200/90 hover:bg-white"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="font-mono text-[10px] font-semibold text-slate-500">
                        Q{q.index + 1} · {q.category}
                      </span>
                      {isAnswered && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />}
                    </div>
                    <p className="text-[11.5px] text-slate-800 leading-snug">{q.question}</p>
                  </button>
                );
              })}
            </div>

            {activeManualQuestion && (
              <div className="rounded-2xl bg-white border border-slate-200 p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[10px] font-semibold text-indigo-600">
                    Q{activeManualQuestion.index + 1}
                  </span>
                  {speechSynthesisSupported && (
                    <button
                      type="button"
                      onClick={() =>
                        handleManualReadAloud(
                          "manual-q",
                          followUpPrompt ?? activeManualQuestion.question
                        )
                      }
                      className="px-2 py-1 rounded-lg border border-slate-200 bg-slate-50 text-[11px] font-medium inline-flex items-center gap-1"
                    >
                      {speakingKey === "manual-q" ? (
                        <VolumeX className="w-3 h-3" />
                      ) : (
                        <Volume2 className="w-3 h-3" />
                      )}
                      <span>{speakingKey === "manual-q" ? "Stop" : "Read Aloud"}</span>
                    </button>
                  )}
                </div>

                <p className="text-[13px] font-medium text-slate-900 leading-relaxed">
                  {followUpPrompt ?? activeManualQuestion.question}
                </p>

                {isRecording ? (
                  <button
                    type="button"
                    onClick={handleStopManualRecording}
                    className="w-full py-2.5 px-4 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-xs inline-flex items-center justify-center gap-2"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" />
                    <span>Stop Recording ({formatDuration(recordingSeconds)})</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => void handleStartManualRecording()}
                    disabled={submitting}
                    className="w-full py-2.5 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold text-xs inline-flex items-center justify-center gap-2"
                  >
                    <Mic className="w-3.5 h-3.5" />
                    <span>{recordedBlob ? "Record New Take" : "Start Speaking"}</span>
                  </button>
                )}

                {micNote && (
                  <div className="px-3 py-2 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-[11px]">
                    {micNote}
                  </div>
                )}

                {recordedUrl && !isRecording && (
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-2.5 space-y-2">
                    <div className="flex items-center justify-between text-[11px] text-slate-600">
                      <span>Audio ({formatDuration(recordedDurationSec)})</span>
                      <button
                        type="button"
                        onClick={clearDraftRecording}
                        className="inline-flex items-center gap-1 text-[10px] hover:text-slate-900"
                      >
                        <RotateCcw className="w-3 h-3" />
                        <span>Discard</span>
                      </button>
                    </div>
                    <audio controls src={recordedUrl} className="w-full h-9" />
                  </div>
                )}

                <textarea
                  rows={3}
                  value={transcriptText}
                  onChange={(e) => setTranscriptText(e.target.value)}
                  disabled={submitting}
                  placeholder={
                    speechRecognitionSupported
                      ? "Speak naturally or type your explanation here..."
                      : "Type your explanation here..."
                  }
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:border-indigo-500 px-3 py-2 text-xs text-slate-900 focus:outline-none"
                />
                {liveInterim && (
                  <div className="text-[11px] text-indigo-700 italic">Listening: {liveInterim}</div>
                )}
                {submitError && (
                  <div className="px-3 py-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-[11px]">
                    {submitError}
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => void handleSubmitManualAnswer()}
                  disabled={isRecording || submitting || (!recordedBlob && !transcriptText.trim())}
                  className="w-full py-2.5 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 text-white font-semibold text-xs inline-flex items-center justify-center gap-2"
                >
                  {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                  <span>{submitting ? "Submitting..." : "Submit Spoken Answer"}</span>
                </button>

                {(responsesByQuestion.get(activeManualQuestion.index) ?? []).map((r) => (
                  <div key={r.response_id} className="rounded-xl bg-slate-50 border border-slate-200 p-2.5 space-y-1">
                    <div className="flex items-center justify-between text-[10px] font-semibold text-emerald-700">
                      <span className="inline-flex items-center gap-1">
                        <CheckCircle2 className="w-3 h-3" />
                        Recorded Answer
                      </span>
                      <span className="font-mono text-slate-500">{formatDuration(r.duration_seconds)}</span>
                    </div>
                    <p className="text-[11px] text-slate-700">{r.transcript}</p>
                    {r.ai_follow_up_question && !r.follow_up_limit_reached && (
                      <div className="pt-1.5 flex items-center justify-between gap-2 text-[11px] text-indigo-700">
                        <span className="inline-flex items-center gap-1">
                          <MessageCircle className="w-3 h-3 shrink-0" />
                          {r.ai_follow_up_question}
                        </span>
                        <button
                          type="button"
                          onClick={() => setFollowUpPrompt(r.ai_follow_up_question)}
                          className="px-2 py-0.5 rounded bg-indigo-100 hover:bg-indigo-200 font-semibold shrink-0"
                        >
                          Answer
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};
