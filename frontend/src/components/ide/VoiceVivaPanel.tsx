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
  BrowserSpeechRecognition,
  BrowserSpeechRecognitionEvent,
  classifyReadinessIntent,
  getSpeechRecognitionCtor,
  isSpeechSynthesisSupported,
  speakTextChunked,
  stopAllVoiceSpeech,
  warmupVoiceSynthesis
} from "../../utils/voiceSpeech";

export interface VoiceVivaPanelProps {
  sessionId: string;
  activeFile: string | null;
  isActiveTab?: boolean;
  candidateName?: string | null;
  onAnsweredCountChange?: (answered: number, total: number) => void;
  onCollapse?: () => void;
}

function firstNameOf(raw?: string | null): string {
  const clean = (raw ?? "").trim();
  if (!clean) return "there";
  return clean.split(/\s+/)[0].slice(0, 30) || "there";
}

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

interface QuestionFollowUpStatus {
  used: number;
  remaining: number;
  latestResponse: CandidateVoiceResponseItem | null;
  limitReached: boolean;
}

function computeQuestionFollowUpStatus(
  question: CandidateVoiceQuestion | null,
  questionResponses: CandidateVoiceResponseItem[],
  maxFollowups: number
): QuestionFollowUpStatus {
  const safeMax = Math.max(0, maxFollowups);
  const latestResponse =
    questionResponses.length > 0
      ? questionResponses[questionResponses.length - 1]
      : null;

  const hasExplicitFollowUpFlags = questionResponses.some(
    (r) => typeof r.is_follow_up === "boolean"
  );
  const followUpCountFromResponses = hasExplicitFollowUpFlags
    ? questionResponses.filter((r) => r.is_follow_up).length
    : Math.max(0, questionResponses.length - 1);
  const maxFollowUpNumber = questionResponses.reduce(
    (acc, r) => Math.max(acc, typeof r.followup_number === "number" ? r.followup_number : 0),
    0
  );
  const used = Math.max(
    typeof question?.followups_used === "number" ? question.followups_used : 0,
    followUpCountFromResponses,
    maxFollowUpNumber
  );

  const computedRemaining = Math.max(0, safeMax - used);
  let remaining =
    typeof question?.followups_remaining === "number"
      ? Math.min(Math.max(0, question.followups_remaining), computedRemaining)
      : computedRemaining;

  if (safeMax === 0 || latestResponse?.follow_up_limit_reached) {
    remaining = 0;
  }

  const latestFollowUpText = (latestResponse?.ai_follow_up_question ?? "").trim();
  const limitReached =
    safeMax === 0 ||
    Boolean(latestResponse?.follow_up_limit_reached) ||
    question?.followups_remaining === 0 ||
    remaining === 0 ||
    !latestFollowUpText;

  return {
    used,
    remaining: limitReached ? 0 : remaining,
    latestResponse,
    limitReached
  };
}

export const VoiceVivaPanel: React.FC<VoiceVivaPanelProps> = ({
  sessionId,
  activeFile,
  isActiveTab = true,
  candidateName,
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
  const [selectedIndex, setSelectedIndex] = useState<number>(0);

  // Conversational Interviewer Lobby stage (prevents abrupt auto-playing Q1 before confirmation)
  const [vivaStage, setVivaStage] = useState<"LOBBY" | "ACTIVE">("LOBBY");
  const [lobbyMessage, setLobbyMessage] = useState<string>("");
  const [isConfirmListening, setIsConfirmListening] = useState(false);
  const [confirmTranscript, setConfirmTranscript] = useState("");
  const [audioBlockedNotice, setAudioBlockedNotice] = useState(false);

  // Follow-up mode (optional override for answering a follow-up right in place)
  const [followUpPrompt, setFollowUpPrompt] = useState<string | null>(null);

  // Speech synthesis (Interviewer Voice Read Aloud) state
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);
  const [autoSpeakEnabled, setAutoSpeakEnabled] = useState<boolean>(true);
  const lastAutoSpokenRef = useRef<string>("");
  const hasSpokenLobbyRef = useRef<string>("");

  // Recording & transcript composer state
  const [isRecording, setIsRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [recordedBlob, setRecordedBlob] = useState<Blob | null>(null);
  const [recordedUrl, setRecordedUrl] = useState<string | null>(null);
  const [recordedFilename, setRecordedFilename] = useState<string>("viva-answer.webm");
  const [recordedDurationSec, setRecordedDurationSec] = useState<number>(0);
  const [transcriptText, setTranscriptText] = useState("");
  const [liveInterim, setLiveInterim] = useState("");
  const [micNote, setMicNote] = useState<string | null>(null);

  // Submission state
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const recordStartMsRef = useRef<number>(0);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const confirmRecRef = useRef<BrowserSpeechRecognition | null>(null);
  const baseTranscriptRef = useRef<string>("");
  const audioPreviewUrlRef = useRef<string | null>(null);
  const recorderCardRef = useRef<HTMLDivElement | null>(null);
  const latestResponseRef = useRef<HTMLDivElement | null>(null);
  const onAnsweredCountChangeRef = useRef(onAnsweredCountChange);
  onAnsweredCountChangeRef.current = onAnsweredCountChange;

  const speechSynthesisSupported = useMemo(() => isSpeechSynthesisSupported(), []);
  const speechRecognitionSupported = useMemo(() => Boolean(getSpeechRecognitionCtor()), []);

  const stopConfirmListening = useCallback(() => {
    const rec = confirmRecRef.current;
    confirmRecRef.current = null;
    if (rec) {
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      try {
        rec.stop();
      } catch {
        // Ignore stop errors
      }
    }
    if (mountedRef.current) {
      setIsConfirmListening(false);
      setConfirmTranscript("");
    }
  }, []);

  const stopSpeechSynthesis = useCallback(() => {
    stopAllVoiceSpeech();
    if (mountedRef.current) {
      setSpeakingKey(null);
    }
  }, []);

  const stopSpeechRecognition = useCallback(() => {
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
    if (mountedRef.current) {
      setLiveInterim("");
    }
  }, []);

  const releaseAudioPreview = useCallback(() => {
    if (audioPreviewUrlRef.current) {
      URL.revokeObjectURL(audioPreviewUrlRef.current);
      audioPreviewUrlRef.current = null;
    }
  }, []);

  const teardownMedia = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    stopSpeechRecognition();

    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder && recorder.state !== "inactive") {
      recorder.ondataavailable = null;
      recorder.onstop = null;
      try {
        recorder.stop();
      } catch {
        // Ignore stop failures
      }
    }

    const stream = streamRef.current;
    streamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors
        }
      }
    }
  }, [stopSpeechRecognition]);

  const clearDraftRecording = useCallback(() => {
    releaseAudioPreview();
    setRecordedBlob(null);
    setRecordedUrl(null);
    setRecordedDurationSec(0);
    setRecordingSeconds(0);
    setLiveInterim("");
    setSubmitError(null);
  }, [releaseAudioPreview]);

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

      const alreadyStarted =
        payload.responses.length > 0 || payload.questions.some((q) => q.answered);
      setVivaStage(alreadyStarted ? "ACTIVE" : "LOBBY");
      const name = firstNameOf(candidateName);
      const qCount = payload.questions.length;
      setLobbyMessage(
        `Hi ${name}! I'm your technical interviewer for the Voice Viva. ` +
          `We have ${qCount} short ${qCount === 1 ? "question" : "questions"} about your solution — ` +
          `each one will appear in writing and be spoken aloud, and you'll answer with your voice. ` +
          `Are you ready to start the Viva now?`
      );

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
      if (mountedRef.current) {
        setLoading(false);
      }
    }
  }, [candidateName, sessionId]);

  useEffect(() => {
    warmupVoiceSynthesis();
    teardownMedia();
    stopConfirmListening();
    stopSpeechSynthesis();
    clearDraftRecording();
    lastAutoSpokenRef.current = "";
    hasSpokenLobbyRef.current = "";
    setFollowUpPrompt(null);
    setTranscriptText("");
    setMicNote(null);
    void loadQuestions();
  }, [clearDraftRecording, loadQuestions, stopConfirmListening, stopSpeechSynthesis, teardownMedia]);

  // Hard silence guard when the candidate switches away from the Voice Viva tab
  useEffect(() => {
    if (!isActiveTab) {
      stopConfirmListening();
      stopSpeechSynthesis();
    }
  }, [isActiveTab, stopConfirmListening, stopSpeechSynthesis]);

  // Compute progress & notify parent header badge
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

  useEffect(() => {
    if (!loading) {
      onAnsweredCountChangeRef.current?.(answeredCount, questions.length);
    }
  }, [answeredCount, loading, questions.length]);

  // Strict unmount cleanup
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      teardownMedia();
      stopConfirmListening();
      stopSpeechSynthesis();
      releaseAudioPreview();
    };
  }, [releaseAudioPreview, stopConfirmListening, stopSpeechSynthesis, teardownMedia]);

  const responsesByQuestion = useMemo(() => {
    const map = new Map<number, CandidateVoiceResponseItem[]>();
    for (const r of responses) {
      const existing = map.get(r.question_index);
      if (existing) {
        existing.push(r);
      } else {
        map.set(r.question_index, [r]);
      }
    }
    return map;
  }, [responses]);

  const activeQuestion = useMemo(
    () => questions.find((q) => q.index === selectedIndex) ?? questions[0] ?? null,
    [questions, selectedIndex]
  );

  const activeResponses = useMemo(() => {
    if (!activeQuestion) return [];
    return responsesByQuestion.get(activeQuestion.index) ?? [];
  }, [activeQuestion, responsesByQuestion]);

  const activeFollowUpStatus = useMemo(
    () => computeQuestionFollowUpStatus(activeQuestion, activeResponses, maxFollowups),
    [activeQuestion, activeResponses, maxFollowups]
  );

  const nextUnansweredQuestion = useMemo(() => {
    if (!activeQuestion || questions.length === 0) return null;
    const after = questions.find(
      (q) => q.index > activeQuestion.index && !answeredIndices.has(q.index)
    );
    if (after) return after;
    const before = questions.find(
      (q) => q.index !== activeQuestion.index && !answeredIndices.has(q.index)
    );
    return before ?? null;
  }, [activeQuestion, answeredIndices, questions]);

  const handleSelectQuestion = useCallback(
    (questionIndex: number, scrollToRecorder = false) => {
      if (isRecording || submitting) return;
      stopConfirmListening();
      stopSpeechSynthesis();
      setSelectedIndex(questionIndex);
      setFollowUpPrompt(null);
      clearDraftRecording();
      setTranscriptText("");
      setMicNote(null);
      if (scrollToRecorder) {
        window.setTimeout(() => {
          recorderCardRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
        }, 40);
      }
    },
    [clearDraftRecording, isRecording, stopConfirmListening, stopSpeechSynthesis, submitting]
  );

  const speakPromptText = useCallback(
    (key: string, text: string) => {
      if (!speechSynthesisSupported || !text.trim()) return;
      setAudioBlockedNotice(false);
      setSpeakingKey(key);
      speakTextChunked(text, {
        rate: 1.01,
        onStart: () => {
          if (mountedRef.current) {
            setSpeakingKey(key);
            setAudioBlockedNotice(false);
          }
        },
        onEnd: () => {
          if (mountedRef.current) {
            setSpeakingKey((curr) => (curr === key ? null : curr));
          }
        },
        onBlockedOrError: (reason) => {
          if (!mountedRef.current) return;
          setSpeakingKey((curr) => (curr === key ? null : curr));
          if (reason === "not-allowed" || reason === "audio-busy") {
            setAudioBlockedNotice(true);
          }
        }
      });
    },
    [speechSynthesisSupported]
  );

  const handleToggleReadAloud = (key: string, text: string) => {
    if (!speechSynthesisSupported) return;
    if (speakingKey === key) {
      stopSpeechSynthesis();
      return;
    }
    speakPromptText(key, text);
  };

  const handleConfirmStartViva = useCallback(() => {
    stopConfirmListening();
    stopSpeechSynthesis();
    lastAutoSpokenRef.current = "";
    setVivaStage("ACTIVE");
  }, [stopConfirmListening, stopSpeechSynthesis]);

  // One-tap conversational voice confirmation for Lobby ("Ready to start?") OR Next Question
  const handleStartVoiceConfirmation = useCallback(
    (mode: "lobby" | "next-question") => {
      if (isConfirmListening || isRecording || submitting) return;
      stopSpeechSynthesis();
      setMicNote(null);

      const SpeechRecCtor = getSpeechRecognitionCtor();
      if (!SpeechRecCtor) {
        setMicNote("Voice confirmation is unavailable in this browser. Click the button instead.");
        return;
      }

      try {
        const rec = new SpeechRecCtor();
        rec.continuous = false;
        rec.interimResults = true;
        rec.lang = "en-US";
        let captured = "";

        rec.onresult = (event: BrowserSpeechRecognitionEvent) => {
          if (!mountedRef.current) return;
          let combined = "";
          for (let i = 0; i < event.results.length; i += 1) {
            combined += `${event.results[i][0]?.transcript ?? ""} `;
          }
          captured = combined.trim();
          setConfirmTranscript(captured);
        };

        rec.onerror = () => {
          stopConfirmListening();
        };

        rec.onend = () => {
          const finalUtterance = captured.trim();
          stopConfirmListening();
          if (!mountedRef.current || !finalUtterance) return;

          const intent = classifyReadinessIntent(finalUtterance);
          const name = firstNameOf(candidateName);
          if (mode === "lobby") {
            if (intent === "wait") {
              const waitReply = `No problem at all, ${name}! Finish up anything you're checking in your code, and just say you're ready or click Start Viva whenever you'd like to begin.`;
              setLobbyMessage(waitReply);
              if (autoSpeakEnabled && isActiveTab) {
                speakPromptText("viva-lobby", waitReply);
              }
            } else if (intent === "ready") {
              handleConfirmStartViva();
            } else {
              const clarifyReply = `Got it — each question will be shown in writing and read aloud, and you'll respond with your voice. Whenever you're ready to start Question 1, say "I'm ready" or click Start Viva Exam.`;
              setLobbyMessage(clarifyReply);
              if (autoSpeakEnabled && isActiveTab) {
                speakPromptText("viva-lobby", clarifyReply);
              }
            }
          } else if (mode === "next-question" && nextUnansweredQuestion) {
            if (intent === "wait") {
              if (autoSpeakEnabled && isActiveTab) {
                speakPromptText(
                  "viva-wait",
                  `Take your time, ${name}. Click Next Question whenever you're ready.`
                );
              }
            } else {
              handleSelectQuestion(nextUnansweredQuestion.index, true);
            }
          }
        };

        confirmRecRef.current = rec;
        rec.start();
        setIsConfirmListening(true);
        setConfirmTranscript("");
      } catch {
        stopConfirmListening();
      }
    },
    [
      autoSpeakEnabled,
      candidateName,
      handleConfirmStartViva,
      handleSelectQuestion,
      isActiveTab,
      isConfirmListening,
      isRecording,
      nextUnansweredQuestion,
      speakPromptText,
      stopConfirmListening,
      stopSpeechSynthesis,
      submitting
    ]
  );

  // Speak Lobby greeting ONLY when the candidate actually opens the Voice Viva tab
  useEffect(() => {
    if (
      !isActiveTab ||
      vivaStage !== "LOBBY" ||
      !autoSpeakEnabled ||
      !speechSynthesisSupported ||
      loading ||
      !enabled ||
      questions.length === 0 ||
      !lobbyMessage
    ) {
      return;
    }
    const sig = `${sessionId}:lobby`;
    if (hasSpokenLobbyRef.current === sig) return;
    hasSpokenLobbyRef.current = sig;
    const timer = window.setTimeout(() => {
      if (mountedRef.current && isActiveTab) {
        speakPromptText("viva-lobby", lobbyMessage);
      }
    }, 140);
    return () => window.clearTimeout(timer);
  }, [
    autoSpeakEnabled,
    enabled,
    isActiveTab,
    loading,
    lobbyMessage,
    questions.length,
    sessionId,
    speakPromptText,
    speechSynthesisSupported,
    vivaStage
  ]);

  // Automatically read each active written question aloud ONLY when Viva tab is visible AND confirmed ACTIVE
  useEffect(() => {
    if (
      !isActiveTab ||
      vivaStage !== "ACTIVE" ||
      !autoSpeakEnabled ||
      !speechSynthesisSupported ||
      loading ||
      !enabled ||
      isRecording ||
      submitting
    ) {
      return;
    }
    if (!activeQuestion) return;
    const textToSpeak = (followUpPrompt ?? activeQuestion.question ?? "").trim();
    if (!textToSpeak) return;
    const speakSignature = `${sessionId}:${activeQuestion.index}:${followUpPrompt ? "fu" : "main"}:${textToSpeak}`;
    if (lastAutoSpokenRef.current === speakSignature) return;
    lastAutoSpokenRef.current = speakSignature;
    const spokenWithPrefix = followUpPrompt
      ? `Follow-up question: ${textToSpeak}`
      : `Question ${activeQuestion.index + 1}. ${textToSpeak}`;
    const timer = window.setTimeout(() => {
      if (mountedRef.current && isActiveTab) {
        speakPromptText("active-prompt", spokenWithPrefix);
      }
    }, 120);
    return () => window.clearTimeout(timer);
  }, [
    activeQuestion,
    autoSpeakEnabled,
    enabled,
    followUpPrompt,
    isActiveTab,
    isRecording,
    loading,
    sessionId,
    speakPromptText,
    speechSynthesisSupported,
    submitting,
    vivaStage
  ]);

  const handleStartRecording = async () => {
    if (isRecording || submitting) return;

    stopConfirmListening();
    stopSpeechSynthesis();
    setMicNote(null);
    setSubmitError(null);
    clearDraftRecording();

    if (
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== "function" ||
      typeof MediaRecorder === "undefined"
    ) {
      setMicNote(
        "Microphone recording is unsupported in this browser. Type your spoken explanation below to submit."
      );
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mountedRef.current) {
        for (const track of stream.getTracks()) {
          track.stop();
        }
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

      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };

      recorder.onstop = () => {
        const elapsedSec = Math.max(
          1,
          Math.round((Date.now() - recordStartMsRef.current) / 1000)
        );
        const resolvedMime = recorder.mimeType || preferredMime || "audio/webm";
        const blob = new Blob(chunksRef.current, { type: resolvedMime });

        // Release mic hardware tracks immediately so browser mic indicator turns off
        for (const track of stream.getTracks()) {
          try {
            track.stop();
          } catch {
            // Ignore track stop errors
          }
        }
        if (streamRef.current === stream) {
          streamRef.current = null;
        }
        if (recorderRef.current === recorder) {
          recorderRef.current = null;
        }

        if (!mountedRef.current) return;

        if (blob.size > 0) {
          releaseAudioPreview();
          const objectUrl = URL.createObjectURL(blob);
          audioPreviewUrlRef.current = objectUrl;
          setRecordedBlob(blob);
          setRecordedUrl(objectUrl);
          setRecordedFilename(filenameForMime(resolvedMime));
          setRecordedDurationSec(elapsedSec);
        }
        setIsRecording(false);
      };

      recorder.start(250);
      setIsRecording(true);
      setRecordingSeconds(0);

      timerRef.current = window.setInterval(() => {
        if (!mountedRef.current) return;
        const sec = Math.floor((Date.now() - recordStartMsRef.current) / 1000);
        setRecordingSeconds(sec);
      }, 500);

      // Optional browser live speech-to-text preview (never blocks audio recording)
      const SpeechRecCtor = getSpeechRecognitionCtor();
      if (SpeechRecCtor) {
        try {
          const recognition = new SpeechRecCtor();
          recognition.continuous = true;
          recognition.interimResults = true;
          recognition.lang = "en-US";

          recognition.onresult = (event: BrowserSpeechRecognitionEvent) => {
            if (!mountedRef.current) return;
            let finalSegment = "";
            let interimSegment = "";
            for (let i = 0; i < event.results.length; i += 1) {
              const result = event.results[i];
              const chunk = result[0]?.transcript ?? "";
              if (result.isFinal) {
                finalSegment += `${chunk} `;
              } else {
                interimSegment += chunk;
              }
            }

            const cleanedFinal = finalSegment.trim();
            const prefix = baseTranscriptRef.current;
            const merged = [prefix, cleanedFinal].filter(Boolean).join(" ").trim();
            if (cleanedFinal) {
              setTranscriptText(merged);
            }
            setLiveInterim(interimSegment.trim());
          };

          recognition.onerror = () => {
            // Silently ignore STT errors; raw audio recording continues unaffected
            if (mountedRef.current) setLiveInterim("");
          };

          recognition.onend = () => {
            if (mountedRef.current) setLiveInterim("");
          };

          recognitionRef.current = recognition;
          recognition.start();
        } catch {
          // SpeechRecognition unavailable or blocked; fallback silently
        }
      }
    } catch (err) {
      teardownMedia();
      if (!mountedRef.current) return;
      const isDenied =
        err instanceof DOMException &&
        (err.name === "NotAllowedError" || err.name === "PermissionDeniedError");
      setMicNote(
        isDenied
          ? "Microphone permission was declined. You can still type your explanation below and submit."
          : "Could not access microphone. You can type your explanation below and submit."
      );
      setIsRecording(false);
    }
  };

  const handleStopRecording = () => {
    if (!isRecording) return;
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    stopSpeechRecognition();

    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch {
        teardownMedia();
        setIsRecording(false);
      }
    } else {
      teardownMedia();
      setIsRecording(false);
    }
  };

  const handleSubmitAnswer = async () => {
    if (!activeQuestion || isRecording || submitting) return;
    const trimmedTranscript = transcriptText.trim();
    if (!recordedBlob && !trimmedTranscript) return;

    const isFollowUpSubmission = Boolean(followUpPrompt);
    if (isFollowUpSubmission && activeFollowUpStatus.limitReached) {
      setFollowUpPrompt(null);
      return;
    }

    const promptToAnswer = followUpPrompt ?? activeQuestion.question;
    const durationToSubmit = recordedBlob
      ? Math.max(1, recordedDurationSec || recordingSeconds)
      : Math.max(1, Math.round(trimmedTranscript.split(/\s+/).length / 2.5));

    setSubmitting(true);
    setSubmitError(null);
    stopSpeechSynthesis();

    try {
      const res = await submitVoiceVivaResponse(sessionId, {
        question_index: activeQuestion.index,
        question_text: promptToAnswer,
        transcript_hint: trimmedTranscript,
        duration_seconds: durationToSubmit,
        audio: recordedBlob,
        audio_filename: recordedBlob ? recordedFilename : undefined,
        is_follow_up: isFollowUpSubmission
      });

      if (!mountedRef.current) return;

      const resolvedIsFollowUp =
        typeof res.is_follow_up === "boolean" ? res.is_follow_up : isFollowUpSubmission;
      const priorFollowUps = activeFollowUpStatus.used;
      const resolvedFollowUpNumber =
        typeof res.followup_number === "number"
          ? res.followup_number
          : resolvedIsFollowUp
          ? priorFollowUps + 1
          : 0;
      const nextUsed = resolvedIsFollowUp
        ? Math.max(priorFollowUps, resolvedFollowUpNumber)
        : priorFollowUps;
      const resolvedFollowUpsRemaining =
        typeof res.followups_remaining === "number"
          ? Math.max(0, res.followups_remaining)
          : Math.max(0, maxFollowups - nextUsed);
      const resolvedLimitReached =
        maxFollowups === 0 ||
        Boolean(res.follow_up_limit_reached) ||
        resolvedFollowUpsRemaining === 0 ||
        !res.ai_follow_up_question.trim();

      const createdItem: CandidateVoiceResponseItem = {
        response_id: res.response_id,
        question_index: res.question_index,
        question_text: promptToAnswer,
        transcript: res.transcript,
        duration_seconds: res.duration_seconds,
        has_audio: res.has_audio,
        ai_follow_up_question: resolvedLimitReached ? "" : res.ai_follow_up_question,
        submitted_at: new Date().toISOString(),
        is_follow_up: resolvedIsFollowUp,
        followup_number: resolvedFollowUpNumber,
        follow_up_limit_reached: resolvedLimitReached
      };

      setResponses((prev) => [...prev, createdItem]);
      setQuestions((prev) =>
        prev.map((q) =>
          q.index === activeQuestion.index
            ? {
                ...q,
                answered: true,
                followups_used: nextUsed,
                followups_remaining: resolvedLimitReached ? 0 : resolvedFollowUpsRemaining
              }
            : q
        )
      );
      onAnsweredCountChangeRef.current?.(res.answered_count, res.total_questions);

      setFollowUpPrompt(null);
      setTranscriptText("");
      clearDraftRecording();

      // Natural human interviewer spoken response after recording answer
      if (isActiveTab && autoSpeakEnabled && speechSynthesisSupported) {
        if (!resolvedLimitReached && createdItem.ai_follow_up_question.trim()) {
          const fuText = createdItem.ai_follow_up_question.trim();
          // Pre-mark signature so clicking "Record Follow-Up" doesn't repeat the same audio twice
          lastAutoSpokenRef.current = `${sessionId}:${activeQuestion.index}:fu:${fuText}`;
          window.setTimeout(() => {
            if (mountedRef.current && isActiveTab) {
              speakPromptText(
                `followup-${createdItem.response_id}`,
                `Thanks for explaining that. Quick follow-up: ${fuText}`
              );
            }
          }, 160);
        } else {
          const nextQ = questions.find(
            (q) =>
              q.index !== activeQuestion.index &&
              !answeredIndices.has(q.index) &&
              q.index > activeQuestion.index
          ) ??
            questions.find(
              (q) => q.index !== activeQuestion.index && !answeredIndices.has(q.index)
            );
          const allDone = res.answered_count >= res.total_questions || !nextQ;
          const transitionSpeech = allDone
            ? `That covers all ${res.total_questions} Viva questions — thank you so much for walking me through your work! Whenever your code is ready, click Submit Assessment at the top right to finish.`
            : `Great, I've recorded your answer for Question ${activeQuestion.index + 1}. Whenever you're ready to move on to Question ${nextQ.index + 1}, click Next Question or confirm with your voice.`;
          window.setTimeout(() => {
            if (mountedRef.current && isActiveTab) {
              speakPromptText(`transition-${createdItem.response_id}`, transitionSpeech);
            }
          }, 160);
        }
      }
      window.setTimeout(() => {
        latestResponseRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }, 40);
    } catch (err) {
      if (!mountedRef.current) return;
      setSubmitError(
        err instanceof Error ? err.message : "Failed to submit spoken answer. Please try again."
      );
    } finally {
      if (mountedRef.current) {
        setSubmitting(false);
      }
    }
  };

  const handleStartFollowUp = (followUpQuestion: string) => {
    if (isRecording || submitting || activeFollowUpStatus.limitReached) return;
    stopSpeechSynthesis();
    clearDraftRecording();
    setTranscriptText("");
    setMicNote(null);
    setFollowUpPrompt(followUpQuestion);
    window.setTimeout(() => {
      recorderCardRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, 40);
  };

  const progressPct =
    questions.length > 0 ? Math.min(100, Math.round((answeredCount / questions.length) * 100)) : 0;

  const canSubmit =
    !isRecording && !submitting && (Boolean(recordedBlob) || transcriptText.trim().length > 0);

  return (
    <div className="h-full flex flex-col bg-white text-xs min-h-0">
      {/* Standalone 36px Header (rendered when VoiceVivaPanel owns the right pane directly) */}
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

      {/* Progress Summary Strip */}
      <div className="px-3.5 py-2.5 border-b border-slate-200/90 bg-white shrink-0 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="text-[11px] font-semibold text-slate-800">
              Oral Code Explanation
            </span>
            {activeFile && (
              <span
                title={`Currently viewing ${activeFile}`}
                className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-500 font-mono text-[10px] inline-flex items-center gap-1 truncate max-w-[130px]"
              >
                <FileCode2 className="w-2.5 h-2.5 shrink-0" />
                <span className="truncate">{activeFile.split("/").pop()}</span>
              </span>
            )}
          </div>
          <span className="text-[11px] font-mono font-medium text-slate-600 shrink-0">
            Answered {answeredCount} of {questions.length}
          </span>
        </div>

        {!loading && enabled && (
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span
              title={`Voice Viva depth: ${formatDepthLabel(voiceVivaDepth)} (${formatFollowUpLimitLabel(
                maxFollowups
              )})`}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50/80 border border-indigo-200/70 text-indigo-700 text-[10px] font-medium"
            >
              <Sparkles className="w-2.5 h-2.5 shrink-0" />
              <span>
                {formatDepthLabel(voiceVivaDepth)} · {formatFollowUpLimitLabel(maxFollowups)}
              </span>
            </span>

            {speechSynthesisSupported && (
              <button
                type="button"
                onClick={() => {
                  const next = !autoSpeakEnabled;
                  setAutoSpeakEnabled(next);
                  if (!next) {
                    stopSpeechSynthesis();
                  } else if (vivaStage === "LOBBY" && lobbyMessage) {
                    speakPromptText("viva-lobby", lobbyMessage);
                  } else if (activeQuestion) {
                    speakPromptText("active-prompt", followUpPrompt ?? activeQuestion.question);
                  }
                }}
                title="Toggle automatic spoken interviewer voice for written questions & follow-ups"
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-medium transition ${
                  autoSpeakEnabled
                    ? "bg-emerald-50 border-emerald-200 text-emerald-700 hover:bg-emerald-100"
                    : "bg-slate-100 border-slate-200 text-slate-500 hover:bg-slate-200"
                }`}
              >
                {autoSpeakEnabled ? (
                  <>
                    <Volume2 className="w-2.5 h-2.5 shrink-0" />
                    <span>Interviewer Voice: On</span>
                  </>
                ) : (
                  <>
                    <VolumeX className="w-2.5 h-2.5 shrink-0" />
                    <span>Interviewer Voice: Muted</span>
                  </>
                )}
              </button>
            )}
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
      <div className="flex-1 overflow-y-auto px-3.5 py-3.5 space-y-4 bg-[#fafbfc]">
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
        ) : vivaStage === "LOBBY" ? (
          <div className="rounded-2xl bg-white border border-indigo-200/80 shadow-[0_2px_10px_rgba(79,70,229,0.08)] p-4 space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="relative w-9 h-9 rounded-xl bg-indigo-50 border border-indigo-200 flex items-center justify-center shrink-0">
                  <Mic className="w-4 h-4 text-indigo-600" />
                  {speakingKey === "viva-lobby" && (
                    <span className="absolute -top-1 -right-1 flex h-2.5 w-2.5">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                      <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500" />
                    </span>
                  )}
                </div>
                <div className="min-w-0">
                  <div className="text-[13px] font-semibold text-slate-900">
                    Technical Viva Interviewer
                  </div>
                  <div className="text-[11px] text-slate-500">
                    {speakingKey === "viva-lobby"
                      ? "Speaking aloud..."
                      : isConfirmListening
                      ? "Listening for your confirmation..."
                      : `${questions.length} written & spoken questions ready`}
                  </div>
                </div>
              </div>

              {speechSynthesisSupported && (
                <button
                  type="button"
                  onClick={() => handleToggleReadAloud("viva-lobby", lobbyMessage)}
                  className="px-2 py-1 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-600 text-[11px] font-medium inline-flex items-center gap-1 shrink-0 transition"
                >
                  {speakingKey === "viva-lobby" ? (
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

            {audioBlockedNotice && (
              <div className="px-3 py-2 rounded-xl bg-indigo-50 border border-indigo-200 flex items-center justify-between gap-2">
                <span className="text-[11px] text-indigo-800 font-medium">
                  Tap to hear your interviewer greet you.
                </span>
                <button
                  type="button"
                  onClick={() => speakPromptText("viva-lobby", lobbyMessage)}
                  className="px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-semibold shrink-0 transition"
                >
                  Hear Voice
                </button>
              </div>
            )}

            <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 text-[12.5px] text-slate-800 leading-relaxed">
              {lobbyMessage}
            </div>

            {confirmTranscript && (
              <div className="px-3 py-1.5 rounded-lg bg-indigo-50 border border-indigo-200 text-[11px] text-indigo-800 italic">
                Heard: &ldquo;{confirmTranscript}&rdquo;
              </div>
            )}

            {micNote && (
              <div className="px-3 py-2 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-800">
                {micNote}
              </div>
            )}

            <div className="space-y-2 pt-1">
              <button
                type="button"
                onClick={handleConfirmStartViva}
                className="w-full py-2.5 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-semibold text-xs inline-flex items-center justify-center gap-2 shadow-sm transition"
              >
                <span>Yes, Start Viva Exam</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>

              {speechRecognitionSupported && (
                <button
                  type="button"
                  onClick={() =>
                    isConfirmListening
                      ? stopConfirmListening()
                      : handleStartVoiceConfirmation("lobby")
                  }
                  className={`w-full py-2 px-4 rounded-xl border font-semibold text-xs inline-flex items-center justify-center gap-2 transition ${
                    isConfirmListening
                      ? "bg-rose-50 border-rose-300 text-rose-700"
                      : "bg-white hover:bg-slate-50 border-slate-200 text-slate-700"
                  }`}
                >
                  <Mic className="w-3.5 h-3.5" />
                  <span>
                    {isConfirmListening
                      ? "Listening... (Say 'Yes, ready' or 'Wait a minute')"
                      : "Respond by Voice ('Ready' / 'Need a minute')"}
                  </span>
                </button>
              )}
            </div>
          </div>
        ) : (
          <>
            {/* Question Selector List */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-0.5">
                Questions
              </div>
              <div className="space-y-1.5">
                {questions.map((q) => {
                  const isSelected = activeQuestion?.index === q.index;
                  const isAnswered = answeredIndices.has(q.index);
                  const qResponses = responsesByQuestion.get(q.index) ?? [];
                  const qStatus = computeQuestionFollowUpStatus(q, qResponses, maxFollowups);
                  return (
                    <button
                      key={q.index}
                      type="button"
                      disabled={isRecording || submitting}
                      onClick={() => handleSelectQuestion(q.index)}
                      className={`w-full text-left px-3 py-2.5 rounded-xl border transition disabled:opacity-60 ${
                        isSelected
                          ? "bg-white border-indigo-400 shadow-[0_1px_4px_rgba(79,70,229,0.1)] ring-1 ring-indigo-500/15"
                          : "bg-white/80 border-slate-200/90 hover:bg-white hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className="font-mono text-[10px] font-semibold text-slate-400">
                            Q{q.index + 1}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded-md border text-[10px] font-medium truncate ${categoryPillClass(
                              q.category
                            )}`}
                          >
                            {q.category}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          {isAnswered && maxFollowups > 0 && (
                            <span
                              className={`px-1.5 py-0.5 rounded-md border text-[10px] font-medium ${
                                qStatus.limitReached
                                  ? "bg-emerald-50 text-emerald-700 border-emerald-200/80"
                                  : "bg-indigo-50 text-indigo-700 border-indigo-200/80"
                              }`}
                            >
                              {qStatus.limitReached
                                ? "Complete"
                                : `Follow-ups left: ${qStatus.remaining}/${maxFollowups}`}
                            </span>
                          )}
                          {isAnswered && (
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                          )}
                        </div>
                      </div>
                      <p className="text-[11px] text-slate-700 leading-snug line-clamp-2">
                        {q.question}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Active Question Prompt & Recorder Card */}
            {activeQuestion && (
              <div
                ref={recorderCardRef}
                className="rounded-2xl bg-white border border-slate-200/90 shadow-[0_1px_3px_rgba(15,23,42,0.04)] p-4 space-y-3.5"
              >
                {/* Prompt Header + Read Aloud */}
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
                    <span className="font-mono text-[10px] font-semibold text-slate-400">
                      Q{activeQuestion.index + 1}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-md border text-[10px] font-semibold ${categoryPillClass(
                        activeQuestion.category
                      )}`}
                    >
                      {activeQuestion.category}
                    </span>
                    {answeredIndices.has(activeQuestion.index) && maxFollowups > 0 && (
                      <span
                        className={`px-2 py-0.5 rounded-md border text-[10px] font-semibold ${
                          activeFollowUpStatus.limitReached
                            ? "bg-emerald-50 text-emerald-700 border-emerald-200/80"
                            : "bg-indigo-50 text-indigo-700 border-indigo-200/80"
                        }`}
                      >
                        {activeFollowUpStatus.limitReached
                          ? "Complete"
                          : `Follow-ups left: ${activeFollowUpStatus.remaining}/${maxFollowups}`}
                      </span>
                    )}
                  </div>

                  {speechSynthesisSupported && (
                    <button
                      type="button"
                      onClick={() =>
                        handleToggleReadAloud(
                          "active-prompt",
                          followUpPrompt ?? activeQuestion.question
                        )
                      }
                      className={`px-2 py-1 rounded-lg border text-[11px] font-medium inline-flex items-center gap-1 transition shrink-0 ${
                        speakingKey === "active-prompt"
                          ? "bg-indigo-50 border-indigo-200 text-indigo-700"
                          : "bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                      }`}
                    >
                      {speakingKey === "active-prompt" ? (
                        <>
                          <VolumeX className="w-3 h-3" />
                          <span>Stop</span>
                        </>
                      ) : (
                        <>
                          <Volume2 className="w-3 h-3" />
                          <span>Read Aloud</span>
                        </>
                      )}
                    </button>
                  )}
                </div>

                {/* Follow-Up Mode Banner (if answering an AI follow-up) */}
                {followUpPrompt ? (
                  <div className="rounded-xl bg-indigo-50/80 border border-indigo-200/90 p-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-indigo-700 inline-flex items-center gap-1">
                        <Sparkles className="w-3 h-3" />
                        Answering Follow-Up
                        {maxFollowups > 0
                          ? ` (${Math.min(activeFollowUpStatus.used + 1, maxFollowups)} of ${maxFollowups})`
                          : ""}
                      </span>
                      <button
                        type="button"
                        onClick={() => setFollowUpPrompt(null)}
                        className="text-[10px] font-medium text-indigo-600 hover:text-indigo-900 underline"
                      >
                        Back to main question
                      </button>
                    </div>
                    <p className="text-[13px] font-medium text-slate-900 leading-relaxed">
                      {followUpPrompt}
                    </p>
                  </div>
                ) : (
                  <p className="text-[13px] font-medium text-slate-900 leading-relaxed">
                    {activeQuestion.question}
                  </p>
                )}

                {/* Microphone Recorder Controls */}
                <div className="space-y-2.5 pt-1">
                  {isRecording ? (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={handleStopRecording}
                        className="flex-1 py-2.5 px-4 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-xs inline-flex items-center justify-center gap-2 shadow-sm transition"
                      >
                        <Square className="w-3.5 h-3.5 fill-current" />
                        <span>Stop Recording</span>
                      </button>

                      <div className="px-3 py-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 font-mono text-xs font-semibold inline-flex items-center gap-2 shrink-0">
                        <span className="relative flex h-2 w-2">
                          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-rose-400 opacity-75" />
                          <span className="relative inline-flex rounded-full h-2 w-2 bg-rose-600" />
                        </span>
                        <span>{formatDuration(recordingSeconds)}</span>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void handleStartRecording()}
                      disabled={submitting}
                      className="w-full py-2.5 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white font-semibold text-xs inline-flex items-center justify-center gap-2 shadow-sm transition"
                    >
                      <Mic className="w-3.5 h-3.5" />
                      <span>{recordedBlob ? "Record New Take" : "Start Speaking"}</span>
                    </button>
                  )}

                  {micNote && (
                    <div className="px-3 py-2 rounded-lg bg-amber-50 border border-amber-200/90 text-amber-800 text-[11px] leading-relaxed">
                      {micNote}
                    </div>
                  )}

                  {/* Local Audio Preview */}
                  {recordedUrl && !isRecording && (
                    <div className="rounded-xl bg-slate-50 border border-slate-200 p-2.5 space-y-2">
                      <div className="flex items-center justify-between text-[11px] text-slate-600">
                        <span className="font-medium">
                          Recorded audio ({formatDuration(recordedDurationSec)})
                        </span>
                        <button
                          type="button"
                          onClick={clearDraftRecording}
                          className="text-slate-500 hover:text-slate-900 inline-flex items-center gap-1 text-[10px] font-medium transition"
                        >
                          <RotateCcw className="w-3 h-3" />
                          <span>Discard</span>
                        </button>
                      </div>
                      <audio controls src={recordedUrl} className="w-full h-9" />
                    </div>
                  )}
                </div>

                {/* Live Speech Preview + Editable Spoken Notes / Transcript Fallback */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor="voice-viva-transcript"
                      className="text-[11px] font-semibold text-slate-700"
                    >
                      Spoken Notes / Transcript (Optional)
                    </label>
                    {isRecording && speechRecognitionSupported && (
                      <span className="text-[10px] text-indigo-600 font-medium">
                        Live preview active
                      </span>
                    )}
                  </div>
                  <textarea
                    id="voice-viva-transcript"
                    rows={3}
                    value={transcriptText}
                    onChange={(e) => setTranscriptText(e.target.value)}
                    disabled={submitting}
                    placeholder="Speak naturally or type your explanation here as a fallback..."
                    className="w-full rounded-xl border border-slate-200 bg-slate-50/70 focus:bg-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none leading-relaxed resize-y transition"
                  />
                  {liveInterim && (
                    <div className="px-2.5 py-1.5 rounded-lg bg-indigo-50/60 border border-indigo-100 text-[11px] text-indigo-700 italic leading-relaxed">
                      Listening: {liveInterim}
                    </div>
                  )}
                </div>

                {submitError && (
                  <div className="px-3 py-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-[11px] leading-relaxed">
                    {submitError}
                  </div>
                )}

                {/* Submit Spoken Answer Button */}
                <button
                  type="button"
                  onClick={() => void handleSubmitAnswer()}
                  disabled={!canSubmit}
                  className="w-full py-2.5 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 disabled:hover:bg-indigo-600 text-white font-semibold text-xs inline-flex items-center justify-center gap-2 shadow-sm transition"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Submitting Spoken Answer...</span>
                    </>
                  ) : (
                    <>
                      <Send className="w-3.5 h-3.5" />
                      <span>
                        {followUpPrompt ? "Submit Follow-Up Answer" : "Submit Spoken Answer"}
                      </span>
                    </>
                  )}
                </button>
              </div>
            )}

            {/* Previously Submitted Answers & Voice Agent Follow-Up Cards */}
            {activeResponses.length > 0 && (
              <div className="space-y-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-0.5">
                  Submitted Responses ({activeResponses.length})
                </div>

                {activeResponses.map((item, idx) => {
                  const isLatest = idx === activeResponses.length - 1;
                  const responseLabel = item.is_follow_up
                    ? `Follow-Up Answer #${
                        item.followup_number && item.followup_number > 0
                          ? item.followup_number
                          : idx
                      }`
                    : idx === 0
                    ? "Recorded Answer"
                    : "Updated Answer";
                  const canShowFollowUpBox =
                    isLatest &&
                    !activeFollowUpStatus.limitReached &&
                    Boolean(item.ai_follow_up_question.trim());

                  return (
                    <div
                      key={item.response_id}
                      ref={isLatest ? latestResponseRef : undefined}
                      className="rounded-2xl bg-white border border-slate-200/90 p-3.5 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold text-emerald-700 inline-flex items-center gap-1">
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                          {responseLabel}
                        </span>
                        <div className="flex items-center gap-1.5 text-[10px] font-mono text-slate-500">
                          {item.has_audio && (
                            <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                              Audio
                            </span>
                          )}
                          <span>{formatDuration(item.duration_seconds)}</span>
                        </div>
                      </div>

                      {item.question_text && item.question_text !== activeQuestion?.question && (
                        <div className="text-[11px] text-slate-500">
                          <span className="font-medium text-slate-600">Prompt: </span>
                          {item.question_text}
                        </div>
                      )}

                      {/* Verbatim Transcript */}
                      <div className="rounded-xl bg-slate-50 border border-slate-200/80 px-3 py-2.5 space-y-1">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                          Recorded Transcript
                        </div>
                        <p className="text-[12px] text-slate-700 leading-relaxed whitespace-pre-wrap">
                          {item.transcript || "Audio recorded (no text transcript provided)."}
                        </p>
                      </div>

                      {/* Voice Agent Follow-Up Question Card (strictly bounded) OR Completion Strip */}
                      {canShowFollowUpBox ? (
                        <div className="rounded-xl bg-indigo-50/70 border border-indigo-200/80 p-3 space-y-2.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[10px] font-semibold uppercase tracking-wider text-indigo-700 inline-flex items-center gap-1">
                              <MessageCircle className="w-3 h-3" />
                              Voice Agent Follow-Up
                            </span>
                            {speechSynthesisSupported && (
                              <button
                                type="button"
                                onClick={() =>
                                  handleToggleReadAloud(
                                    `followup-${item.response_id}`,
                                    item.ai_follow_up_question
                                  )
                                }
                                title={
                                  speakingKey === `followup-${item.response_id}`
                                    ? "Stop reading"
                                    : "Read follow-up aloud"
                                }
                                className="p-1 rounded-md hover:bg-indigo-100 text-indigo-600 transition"
                              >
                                {speakingKey === `followup-${item.response_id}` ? (
                                  <VolumeX className="w-3.5 h-3.5" />
                                ) : (
                                  <Volume2 className="w-3.5 h-3.5" />
                                )}
                              </button>
                            )}
                          </div>

                          <p className="text-[12px] font-medium text-slate-800 leading-relaxed">
                            {item.ai_follow_up_question}
                          </p>

                          <button
                            type="button"
                            disabled={isRecording || submitting}
                            onClick={() => handleStartFollowUp(item.ai_follow_up_question)}
                            className="px-3 py-1.5 rounded-lg bg-white hover:bg-indigo-600 hover:text-white border border-indigo-200 text-indigo-700 font-semibold text-[11px] inline-flex items-center gap-1.5 transition disabled:opacity-50"
                          >
                            <Mic className="w-3 h-3" />
                            <span>Record Follow-Up</span>
                          </button>
                        </div>
                      ) : isLatest ? (
                        <div className="rounded-xl bg-emerald-50/80 border border-emerald-200/90 px-3 py-2.5 flex items-center justify-between gap-2.5 flex-wrap">
                          <div className="flex items-start gap-2 min-w-0 flex-1">
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                            <p className="text-[11px] font-medium text-emerald-800 leading-relaxed">
                              {nextUnansweredQuestion
                                ? `Response recorded — ready for Question ${nextUnansweredQuestion.index + 1} whenever you confirm.`
                                : "All Voice Viva questions complete! Click Submit Assessment in the top right when ready."}
                            </p>
                          </div>
                          {nextUnansweredQuestion && (
                            <div className="flex items-center gap-1.5 shrink-0">
                              {speechRecognitionSupported && (
                                <button
                                  type="button"
                                  disabled={isRecording || submitting}
                                  onClick={() =>
                                    isConfirmListening
                                      ? stopConfirmListening()
                                      : handleStartVoiceConfirmation("next-question")
                                  }
                                  title="Confirm moving to next question by voice"
                                  className={`px-2 py-1.5 rounded-lg border font-semibold text-[11px] inline-flex items-center gap-1 transition disabled:opacity-50 ${
                                    isConfirmListening
                                      ? "bg-rose-50 border-rose-300 text-rose-700"
                                      : "bg-white hover:bg-emerald-100 border-emerald-300 text-emerald-700"
                                  }`}
                                >
                                  <Mic className="w-3 h-3" />
                                  <span>{isConfirmListening ? "Listening..." : "Say Ready"}</span>
                                </button>
                              )}
                              <button
                                type="button"
                                disabled={isRecording || submitting}
                                onClick={() => handleSelectQuestion(nextUnansweredQuestion.index, true)}
                                className="px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-[11px] inline-flex items-center gap-1 shrink-0 shadow-sm transition disabled:opacity-50"
                              >
                                <span>Start Q{nextUnansweredQuestion.index + 1}</span>
                                <ArrowRight className="w-3 h-3" />
                              </button>
                            </div>
                          )}
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};
