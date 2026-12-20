import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Eye,
  FileCode2,
  FileEdit,
  FilePlus2,
  FolderSearch,
  GitCompare,
  Loader2,
  MessageSquare,
  PanelRightClose,
  Search,
  Send,
  Shield,
  Sparkles,
  Square,
  Terminal,
  Trash2,
  Wrench,
  X
} from "lucide-react";
import {
  AgentStepCitation,
  AssessmentDossier,
  AvailableModelItem,
  cancelWorkspaceAgentRun,
  clearWorkspaceAgentHistory,
  ContextMetrics,
  getWorkspaceAgentHistory,
  getWorkspaceAgentMemory,
  listAvailableModels,
  OrganizerAgentChatResponse,
  OrganizerAgentMessage,
  OrganizerAgentMode,
  OrganizerTaskMode,
  streamChatWithWorkspaceAgent,
  WorkspaceMemoryState
} from "../../api/organizerApi";
import { GroundTruthIncident, IncidentTicket } from "../../types/schemas";
import { MarkdownMessage } from "../ide/MarkdownMessage";
import { AssessmentDossierTab, GuideSubTab } from "./AssessmentDossierTab";
import { isEphemeralDiffPath } from "./DiffViewerPanel";
import {
  EMPTY_MEMORY_STATE,
  normalizeWorkspaceMemory,
  WorkspaceMemoryTab
} from "./WorkspaceMemoryTab";

export type RightPanelTab = "agent" | "guide" | "memory";

interface Props {
  assessmentId: string;
  hasProjectFiles: boolean;
  activeEditorFile: string | null;
  dossier: AssessmentDossier | null;
  problemStatementMd: string;
  incidentDiff: string;
  filesChanged: string[];
  incidentTicket: IncidentTicket | null;
  groundTruth: GroundTruthIncident | null;
  requestedTab?: { tab: RightPanelTab; nonce: number } | null;
  workspaceSyncNonce?: number;
  repoResetNonce?: number;
  onOpenFile: (path: string) => void;
  onOpenDiff: () => void;
  onAgentAppliedChanges: (response: OrganizerAgentChatResponse) => void;
  onProblemStatementSaved: (nextMd: string) => void;
  onCollapse: () => void;
}

const STARTER_PROMPTS: Array<{
  label: string;
  mode: OrganizerAgentMode;
  taskMode?: OrganizerTaskMode;
  prompt: string;
}> = [
  {
    label: "Build a new project or feature from scratch",
    mode: "agent",
    taskMode: "build",
    prompt:
      "Build a clean, working multi-file Python service with automated pytest unit tests in this workspace, run the tests, and verify everything passes cleanly."
  },
  {
    label: "Find & fix bugs in this repository",
    mode: "agent",
    taskMode: "debug_fix",
    prompt:
      "Inspect the files in this repository, run the test suite, diagnose any bugs or edge-case defects, fix them cleanly, and re-run tests to confirm everything is green."
  },
  {
    label: "Inject realistic production bugs + assessment brief",
    mode: "agent",
    taskMode: "inject_scenario",
    prompt:
      "Inspect or build the project in this workspace, inject 1-2 realistic non-syntax production bugs, verify with tests, and save a natural-language candidate problem statement plus private hidden verification tests."
  },
  {
    label: "Review repo & brainstorm architecture / scenarios",
    mode: "chat",
    prompt:
      "Inspect this workspace and suggest architectural improvements or 3 realistic engineering assessment scenarios tailored to this codebase."
  }
];

const FALLBACK_MODEL_OPTIONS: AvailableModelItem[] = [
  { id: "gemini-4-neon", label: "Gemini 4 Neon", tier: "coding" },
  { id: "gemini-3.8-flash", label: "Gemini 3.8 Flash", tier: "coding" },
  { id: "gemini-3.5-flash", label: "Gemini 3.5 Flash", tier: "balanced" },
  { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash Lite", tier: "lite" },
  { id: "gemini-2.5-pro", label: "Gemini 2.5 Pro", tier: "coding" },
  { id: "gemini-2.5-flash", label: "Gemini 2.5 Flash", tier: "balanced" }
];

const TASK_MODE_OPTIONS: Array<{ value: OrganizerTaskMode; label: string }> = [
  { value: "auto", label: "Auto Orchestrator" },
  { value: "build", label: "Build / Feature" },
  { value: "debug_fix", label: "Find & Fix Bugs" },
  { value: "inject_scenario", label: "Inject Bug & Brief" },
  { value: "review_refactor", label: "Refactor / Tests" }
];

function stepIcon(action: string): React.ReactNode {
  const icons: Record<string, React.ReactNode> = {
    LIST_FILES: <FolderSearch className="w-3.5 h-3.5 text-slate-400 shrink-0" />,
    READ_FILE: <Eye className="w-3.5 h-3.5 text-sky-600 shrink-0" />,
    SEARCH_CODE: <Search className="w-3.5 h-3.5 text-indigo-500 shrink-0" />,
    CREATE_FILE: <FilePlus2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />,
    EDIT_FILE: <FileEdit className="w-3.5 h-3.5 text-amber-600 shrink-0" />,
    DELETE_FILE: <Trash2 className="w-3.5 h-3.5 text-rose-600 shrink-0" />,
    RUN_TESTS: <Terminal className="w-3.5 h-3.5 text-violet-600 shrink-0" />,
    SCENARIO_SAVED: <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />,
    GUARDRAIL: <Shield className="w-3.5 h-3.5 text-emerald-600 shrink-0" />,
    CANCELLED: <Square className="w-3 h-3 text-rose-500 fill-rose-500/20 shrink-0" />
  };
  return icons[action] ?? <Sparkles className="w-3.5 h-3.5 text-indigo-500 shrink-0" />;
}

const CitedStepsLog: React.FC<{
  steps: AgentStepCitation[];
  filesChanged: string[];
  onOpenFile: (path: string) => void;
  onOpenDiff: () => void;
}> = ({ steps, filesChanged, onOpenFile, onOpenDiff }) => {
  const [expanded, setExpanded] = useState(true);
  const [openDetails, setOpenDetails] = useState<Record<number, boolean>>({});
  const cleanFiles = filesChanged.filter((fp) => !isEphemeralDiffPath(fp));
  if (steps.length === 0 && cleanFiles.length === 0) return null;

  return (
    <div className="rounded-xl bg-[#f7f8fa] border border-[#e4e7ec] overflow-hidden mb-2.5">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="w-full px-3 py-2 flex items-center justify-between gap-2 text-xs text-slate-600 hover:bg-slate-100/70 transition"
      >
        <span className="inline-flex items-center gap-1.5 min-w-0">
          {expanded ? <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" /> : <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />}
          <Wrench className="w-3 h-3 text-indigo-600 shrink-0" />
          <span className="truncate font-medium text-slate-800">
            {steps.length} cited step{steps.length === 1 ? "" : "s"}
          </span>
          {cleanFiles.length > 0 && (
            <span className="px-1.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-semibold">
              {cleanFiles.length} file{cleanFiles.length === 1 ? "" : "s"}
            </span>
          )}
        </span>
      </button>
      {expanded && (
        <div className="px-3 pb-2.5 pt-1 space-y-1 border-t border-[#e4e7ec]/80">
          {steps.map((step, idx) => {
            const hasDetail = Boolean(step.detail?.trim());
            const detailOpen = Boolean(openDetails[step.step_index]);
            const target = step.target_path && !isEphemeralDiffPath(step.target_path) ? step.target_path : null;
            return (
              <div key={`${step.step_index}-${idx}`} className="rounded-lg px-2 py-1.5 hover:bg-white/90 transition text-xs">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="mt-0.5">{stepIcon(step.action)}</span>
                    <div className="min-w-0">
                      <div className="text-slate-700 leading-snug break-words">{step.summary}</div>
                      {target && (
                        <button
                          type="button"
                          onClick={() => onOpenFile(target)}
                          className="mt-0.5 inline-flex items-center gap-1 font-mono text-[11px] text-indigo-600 hover:text-indigo-800 hover:underline"
                        >
                          <FileCode2 className="w-3 h-3" />
                          {target}
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {(step.lines_added > 0 || step.lines_removed > 0) && (
                      <span className="font-mono text-[11px] text-slate-500">
                        <span className="text-emerald-700">+{step.lines_added}</span>
                        {step.lines_removed > 0 && <span className="text-rose-600 ml-1">-{step.lines_removed}</span>}
                      </span>
                    )}
                    {hasDetail && (
                      <button
                        type="button"
                        onClick={() => setOpenDetails((prev) => ({ ...prev, [step.step_index]: !prev[step.step_index] }))}
                        className="text-[11px] font-medium text-slate-400 hover:text-slate-700"
                      >
                        {detailOpen ? "Hide" : "Log"}
                      </button>
                    )}
                  </div>
                </div>
                {hasDetail && detailOpen && (
                  <pre className="mt-1.5 p-2 rounded-lg bg-white border border-[#e4e7ec] text-[11px] font-mono text-slate-600 whitespace-pre-wrap overflow-x-auto max-h-36">
                    {step.detail}
                  </pre>
                )}
              </div>
            );
          })}
          {cleanFiles.length > 0 && (
            <div className="pt-2 mt-1 border-t border-[#e4e7ec]/80 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1.5">
                {cleanFiles.map((fp) => (
                  <button
                    key={fp}
                    type="button"
                    onClick={() => onOpenFile(fp)}
                    className="px-2 py-0.5 rounded-md bg-white border border-[#e4e7ec] text-slate-700 hover:text-indigo-700 hover:border-indigo-300 font-mono text-[11px] transition"
                  >
                    {fp}
                  </button>
                ))}
              </div>
              <button type="button" onClick={onOpenDiff} className="text-xs font-medium text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1">
                <GitCompare className="w-3.5 h-3.5" />
                View Diff
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

function createRunId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `run-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function isAbortError(err: unknown): boolean {
  return (err instanceof DOMException || err instanceof Error) && err.name === "AbortError";
}

function formatLiveStepStatus(step: AgentStepCitation): string {
  const target = step.target_path?.trim();
  switch (step.action) {
    case "CREATE_FILE":
      return target ? `Created ${target}` : step.summary || "Creating file...";
    case "EDIT_FILE":
      return target ? `Edited ${target}` : step.summary || "Editing file...";
    case "DELETE_FILE":
      return target ? `Deleted ${target}` : step.summary || "Removing file...";
    case "READ_FILE":
      return target ? `Read ${target}` : step.summary || "Inspecting file...";
    case "LIST_FILES":
      return step.summary || "Scanning workspace files...";
    case "SEARCH_CODE":
      return step.summary || "Searching repository...";
    case "RUN_TESTS":
      return step.summary || "Running verification tests...";
    case "SCENARIO_SAVED":
      return "Saved scenario, problem brief & hidden verification suite";
    case "GUARDRAIL":
      return step.summary || "Verified workspace guardrails";
    case "CANCELLED":
      return "Stopped by organizer";
    default:
      return step.summary || "Working in staged workspace...";
  }
}

export const WorkspaceAgentPanel: React.FC<Props> = ({
  assessmentId,
  hasProjectFiles,
  activeEditorFile,
  dossier,
  problemStatementMd,
  incidentDiff,
  filesChanged,
  incidentTicket,
  groundTruth,
  requestedTab,
  workspaceSyncNonce = 0,
  repoResetNonce = 0,
  onOpenFile,
  onOpenDiff,
  onAgentAppliedChanges,
  onProblemStatementSaved,
  onCollapse
}) => {
  const [panelTab, setPanelTab] = useState<RightPanelTab>(requestedTab?.tab ?? "agent");
  const [requestedGuideSubTab, setRequestedGuideSubTab] = useState<{ tab: GuideSubTab; nonce: number } | null>(null);
  const [mode, setMode] = useState<OrganizerAgentMode>("agent");
  const [taskMode, setTaskMode] = useState<OrganizerTaskMode>("auto");
  const [availableModels, setAvailableModels] = useState<AvailableModelItem[]>(FALLBACK_MODEL_OPTIONS);
  const [recommendedCodingModel, setRecommendedCodingModel] = useState<string>("gemini-4-neon");
  const [selectedModel, setSelectedModel] = useState<string>(() => {
    try {
      return window.localStorage.getItem("codeflight.workspaceAgentModel") ?? "";
    } catch {
      return "";
    }
  });
  const [messages, setMessages] = useState<OrganizerAgentMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [activeRunMode, setActiveRunMode] = useState<OrganizerAgentMode>("agent");
  const [streamingStatus, setStreamingStatus] = useState<string>("");
  const [streamingSteps, setStreamingSteps] = useState<AgentStepCitation[]>([]);
  const [streamingText, setStreamingText] = useState<string>("");
  const [streamingFilesChanged, setStreamingFilesChanged] = useState<string[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [stoppedNotice, setStoppedNotice] = useState<string | null>(null);
  const [memory, setMemory] = useState<WorkspaceMemoryState>(EMPTY_MEMORY_STATE);
  const [metrics, setMetrics] = useState<ContextMetrics | null>(null);
  const [loadingMemory, setLoadingMemory] = useState(true);

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const activeRunIdRef = useRef<string | null>(null);
  const activeRunModeRef = useRef<OrganizerAgentMode>("agent");
  const streamingStepsRef = useRef<AgentStepCitation[]>([]);
  const streamingTextRef = useRef<string>("");
  const streamingFilesChangedRef = useRef<string[]>([]);
  const stoppedManuallyRef = useRef(false);
  const mountedRef = useRef(true);

  const resetStreamingState = useCallback(() => {
    streamingStepsRef.current = [];
    streamingTextRef.current = "";
    streamingFilesChangedRef.current = [];
    setStreamingStatus("");
    setStreamingSteps([]);
    setStreamingText("");
    setStreamingFilesChanged([]);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    listAvailableModels()
      .then((res) => {
        if (!mountedRef.current) return;
        if (res.models && res.models.length > 0) {
          setAvailableModels(res.models);
        }
        if (res.recommended_coding) {
          setRecommendedCodingModel(res.recommended_coding);
        }
      })
      .catch(() => {
        // Keep curated fallback list
      });
    return () => {
      mountedRef.current = false;
      abortControllerRef.current?.abort();
      abortControllerRef.current = null;
      activeRunIdRef.current = null;
    };
  }, []);

  const handleModelChange = useCallback((nextModel: string) => {
    setSelectedModel(nextModel);
    try {
      if (nextModel) {
        window.localStorage.setItem("codeflight.workspaceAgentModel", nextModel);
      } else {
        window.localStorage.removeItem("codeflight.workspaceAgentModel");
      }
    } catch {
      // Ignore storage errors in restricted contexts
    }
  }, []);

  useEffect(() => {
    if (requestedTab) setPanelTab(requestedTab.tab);
  }, [requestedTab]);

  const refreshMemory = useCallback(async () => {
    try {
      const res = await getWorkspaceAgentMemory(assessmentId);
      if (mountedRef.current) {
        setMemory(normalizeWorkspaceMemory(res.memory));
        if (res.metrics) setMetrics(res.metrics);
      }
    } catch {
      // Non-fatal background refresh
    }
  }, [assessmentId]);

  useEffect(() => {
    if (workspaceSyncNonce > 0) void refreshMemory();
  }, [workspaceSyncNonce, refreshMemory]);

  useEffect(() => {
    if (repoResetNonce > 0) {
      getWorkspaceAgentHistory(assessmentId)
        .then((hist) => mountedRef.current && setMessages(hist))
        .catch(() => undefined);
      void refreshMemory();
    }
  }, [repoResetNonce, assessmentId, refreshMemory]);

  useEffect(() => {
    let active = true;
    const loadController = new AbortController();
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    activeRunIdRef.current = null;
    stoppedManuallyRef.current = false;

    setSending(false);
    resetStreamingState();
    setError(null);
    setStoppedNotice(null);
    setLoadingHistory(true);
    setLoadingMemory(true);

    getWorkspaceAgentHistory(assessmentId, loadController.signal)
      .then((hist) => active && setMessages(hist))
      .catch(() => active && setMessages([]))
      .finally(() => active && setLoadingHistory(false));

    getWorkspaceAgentMemory(assessmentId, loadController.signal)
      .then((res) => {
        if (active) {
          setMemory(normalizeWorkspaceMemory(res.memory));
          setMetrics(res.metrics ?? null);
        }
      })
      .catch(() => {
        if (active) {
          setMemory(EMPTY_MEMORY_STATE);
          setMetrics(null);
        }
      })
      .finally(() => active && setLoadingMemory(false));

    return () => {
      active = false;
      loadController.abort();
    };
  }, [assessmentId]);

  useEffect(() => {
    if (panelTab === "agent") {
      bottomRef.current?.scrollIntoView({
        behavior: streamingText.length > 0 ? "auto" : "smooth",
        block: "end"
      });
    }
  }, [messages, sending, streamingSteps.length, streamingText, stoppedNotice, panelTab]);

  const populateComposer = useCallback((promptText: string, nextMode: OrganizerAgentMode) => {
    setPanelTab("agent");
    setMode(nextMode);
    setInput(promptText);
    window.setTimeout(() => {
      const el = composerRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }
    }, 0);
  }, []);

  const sendMessage = async (textOverride?: string, modeOverride?: OrganizerAgentMode) => {
    const prompt = (textOverride ?? input).trim();
    const activeMode = modeOverride ?? mode;
    if (!prompt || sending) return;

    const controller = new AbortController();
    const runId = createRunId();
    abortControllerRef.current = controller;
    activeRunIdRef.current = runId;
    activeRunModeRef.current = activeMode;
    stoppedManuallyRef.current = false;

    resetStreamingState();
    setActiveRunMode(activeMode);
    setStreamingStatus(
      activeMode === "agent" ? "Inspecting staged workspace..." : "Thinking..."
    );
    setSending(true);
    setError(null);
    setStoppedNotice(null);
    if (!textOverride) setInput("");

    setMessages((prev) => [
      ...prev,
      {
        message_id: `tmp-${Date.now()}`,
        role: "user",
        mode: activeMode,
        content: prompt,
        steps: [],
        files_changed: [],
        scenario_updated: false,
        created_at: new Date().toISOString()
      }
    ]);

    try {
      const res = await streamChatWithWorkspaceAgent(
        assessmentId,
        {
          message: prompt,
          mode: activeMode,
          task_mode: activeMode === "agent" ? taskMode : "auto",
          model: selectedModel || undefined,
          run_id: runId,
          active_editor_file: activeEditorFile
        },
        {
          onStatus: (statusMsg) => {
            if (
              !mountedRef.current ||
              controller.signal.aborted ||
              abortControllerRef.current !== controller
            ) {
              return;
            }
            if (statusMsg.trim()) {
              setStreamingStatus(statusMsg.trim());
            }
          },
          onStep: (step) => {
            if (
              !mountedRef.current ||
              controller.signal.aborted ||
              abortControllerRef.current !== controller
            ) {
              return;
            }
            const nextSteps = [...streamingStepsRef.current, step];
            streamingStepsRef.current = nextSteps;
            setStreamingSteps(nextSteps);
            setStreamingStatus(formatLiveStepStatus(step));

            if (
              step.target_path &&
              (step.action === "CREATE_FILE" ||
                step.action === "EDIT_FILE" ||
                step.action === "DELETE_FILE") &&
              !isEphemeralDiffPath(step.target_path) &&
              !streamingFilesChangedRef.current.includes(step.target_path)
            ) {
              const nextFiles = [...streamingFilesChangedRef.current, step.target_path];
              streamingFilesChangedRef.current = nextFiles;
              setStreamingFilesChanged(nextFiles);
            }
          },
          onDelta: (chunk) => {
            if (
              !mountedRef.current ||
              controller.signal.aborted ||
              abortControllerRef.current !== controller ||
              !chunk
            ) {
              return;
            }
            streamingTextRef.current += chunk;
            setStreamingText(streamingTextRef.current);
            setStreamingStatus("Writing response...");
          }
        },
        controller.signal
      );

      if (controller.signal.aborted || abortControllerRef.current !== controller) return;

      resetStreamingState();
      setMessages((prev) => [...prev, res.message]);
      if (res.context_metrics) setMetrics(res.context_metrics);
      if (res.cancelled || res.message?.cancelled) setStoppedNotice("Stopped by organizer");
      onAgentAppliedChanges(res);
      void refreshMemory();
    } catch (err) {
      if (stoppedManuallyRef.current || controller.signal.aborted || isAbortError(err)) {
        resetStreamingState();
        setStoppedNotice("Stopped by organizer");
        return;
      }
      resetStreamingState();
      setError(err instanceof Error ? err.message : "Workspace Agent request failed.");
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        activeRunIdRef.current = null;
        setSending(false);
      }
    }
  };

  const handleStopRun = async () => {
    if (!sending) return;
    const runId = activeRunIdRef.current;
    const controller = abortControllerRef.current;
    const capturedSteps = [...streamingStepsRef.current];
    const capturedText = streamingTextRef.current;
    const capturedFiles = [...streamingFilesChangedRef.current];
    const capturedMode = activeRunModeRef.current;

    stoppedManuallyRef.current = true;
    abortControllerRef.current = null;
    activeRunIdRef.current = null;

    resetStreamingState();
    setSending(false);
    setError(null);
    setStoppedNotice("Stopped by organizer");

    const localStoppedTurn: OrganizerAgentMessage | null =
      capturedSteps.length > 0 || capturedText.trim().length > 0
        ? {
            message_id: `stopped-${Date.now()}`,
            role: "assistant",
            mode: capturedMode,
            content:
              capturedText.trim() ||
              "Run stopped by organizer. Completed steps above were preserved.",
            steps: capturedSteps,
            files_changed: capturedFiles,
            scenario_updated: false,
            cancelled: true,
            created_at: new Date().toISOString()
          }
        : null;

    if (localStoppedTurn) {
      setMessages((prev) => [...prev, localStoppedTurn]);
    }

    try {
      const cancelPromise = cancelWorkspaceAgentRun(assessmentId, runId ?? undefined).catch(
        () => undefined
      );
      controller?.abort();
      await cancelPromise;
    } finally {
      if (mountedRef.current && !activeRunIdRef.current) {
        const [hist, memRes] = await Promise.all([
          getWorkspaceAgentHistory(assessmentId).catch(() => null),
          getWorkspaceAgentMemory(assessmentId).catch(() => null)
        ]);
        if (mountedRef.current && !activeRunIdRef.current) {
          if (hist && hist.length > 0) {
            const lastMsg = hist[hist.length - 1];
            if (lastMsg.role === "assistant") {
              setMessages(hist);
            } else if (localStoppedTurn) {
              setMessages([...hist, localStoppedTurn]);
            } else {
              setMessages(hist);
            }
          }
          if (memRes) {
            setMemory(normalizeWorkspaceMemory(memRes.memory));
            if (memRes.metrics) setMetrics(memRes.metrics);
          }
        }
      }
      window.setTimeout(() => composerRef.current?.focus(), 0);
    }
  };

  const handleClearChat = async () => {
    try {
      await clearWorkspaceAgentHistory(assessmentId);
      setMessages([]);
      setError(null);
      setStoppedNotice(null);
      void refreshMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear conversation.");
    }
  };

  const cleanFilesChanged = useMemo(
    () => filesChanged.filter((fp) => !isEphemeralDiffPath(fp)),
    [filesChanged]
  );
  const hasGuideContent = Boolean(
    dossier || problemStatementMd.trim() || incidentTicket || groundTruth || incidentDiff.trim() || cleanFilesChanged.length > 0
  );
  const tokenPct = Math.round(metrics?.context_utilization_pct ?? 0);
  const tokenBadgeClass =
    tokenPct > 85 ? "bg-rose-50 text-rose-700" : tokenPct >= 65 ? "bg-amber-50 text-amber-700" : "bg-indigo-50 text-indigo-700";
  const activeFileLabel = activeEditorFile ? activeEditorFile.split("/").slice(-2).join("/") : null;

  const tabButtonCls = (tab: RightPanelTab) =>
    `px-2.5 py-1.5 rounded-lg text-xs font-medium inline-flex items-center gap-1.5 whitespace-nowrap transition ${
      panelTab === tab
        ? "bg-white text-slate-900 shadow-sm ring-1 ring-slate-200/80 font-semibold"
        : "text-slate-600 hover:text-slate-900 hover:bg-slate-200/40"
    }`;

  return (
    <div className="h-full bg-white flex flex-col min-h-0">
      {/* Crisp 3-Tab Right Sidebar Header */}
      <div className="h-11 px-2.5 border-b border-[#e4e7ec] bg-[#fafbfc] flex items-center justify-between gap-1.5 shrink-0">
        <div className="flex items-center gap-1 min-w-0">
          <button type="button" onClick={() => setPanelTab("agent")} className={tabButtonCls("agent")}>
            <Sparkles className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
            Agent
          </button>
          <button type="button" onClick={() => setPanelTab("guide")} className={tabButtonCls("guide")}>
            <BookOpen className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            Guide
            {hasGuideContent && <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />}
          </button>
          <button type="button" onClick={() => setPanelTab("memory")} className={tabButtonCls("memory")}>
            <Brain className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
            Memory
            {tokenPct > 0 && (
              <span className={`px-1.5 py-0 rounded-full text-[10px] font-mono font-semibold ${tokenBadgeClass}`}>
                {tokenPct}%
              </span>
            )}
          </button>
        </div>

        <div className="flex items-center gap-0.5 shrink-0">
          {panelTab === "agent" && messages.length > 0 && !sending && (
            <button type="button" onClick={handleClearChat} title="Clear conversation" className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-200/50 transition">
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button type="button" onClick={onCollapse} title="Collapse Sidebar" className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-200/50 transition">
            <PanelRightClose className="w-4 h-4" />
          </button>
        </div>
      </div>

      {panelTab === "agent" ? (
        <>
          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4 min-h-0">
            {loadingHistory ? (
              <div className="py-10 text-center text-xs text-slate-400 flex flex-col items-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
                <span>Loading workspace history...</span>
              </div>
            ) : messages.length === 0 ? (
              <div className="py-2 space-y-5">
                <div className="space-y-1.5">
                  <div className="text-sm font-semibold text-slate-900">CodeFlight Workspace Agent</div>
                  <p className="text-[13px] text-slate-500 leading-relaxed">
                    Build projects, inject realistic production defects, run verification checks, and author the candidate brief and organizer guide — or switch to{" "}
                    <span className="font-medium text-slate-700">Chat &amp; Plan</span> to brainstorm first.
                  </p>
                </div>
                <div className="space-y-2">
                  <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">Quick Starters</div>
                  <div className="space-y-1.5">
                    {STARTER_PROMPTS.filter((s) => hasProjectFiles || s.label !== "Inject a realistic production bug into this repo").map((starter) => (
                      <button
                        key={starter.label}
                        type="button"
                        onClick={() => populateComposer(starter.prompt, starter.mode)}
                        title="Click to insert into the message box and customize before sending"
                        className="w-full text-left px-3.5 py-2.5 rounded-xl bg-[#f7f8fa] border border-[#e4e7ec] hover:bg-white hover:border-indigo-300 transition flex items-center justify-between gap-2 group"
                      >
                        <span className="text-[13px] text-slate-700 group-hover:text-slate-900">{starter.label}</span>
                        <span className={`px-2 py-0.5 rounded-md text-[10px] font-semibold shrink-0 ${starter.mode === "agent" ? "bg-indigo-50 text-indigo-700" : "bg-white border border-[#e4e7ec] text-slate-600"}`}>
                          {starter.mode === "agent" ? "Agent" : "Plan"}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              messages.map((msg) =>
                msg.role === "user" ? (
                  <div key={msg.message_id} className="flex justify-end">
                    <div className="max-w-[88%] rounded-xl bg-slate-900 text-white px-3.5 py-2.5 text-[13px] leading-relaxed">
                      <div className="whitespace-pre-wrap">{msg.content}</div>
                    </div>
                  </div>
                ) : (
                  <div key={msg.message_id} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-medium text-slate-500 inline-flex items-center gap-1.5">
                        {msg.mode === "agent" ? <Code2 className="w-3.5 h-3.5 text-indigo-600" /> : <MessageSquare className="w-3.5 h-3.5 text-slate-400" />}
                        {msg.mode === "agent" ? "Coding Agent" : "Chat & Plan"}
                        {msg.cancelled && (
                          <span className="px-1.5 py-0.5 rounded-md bg-slate-100 border border-[#e4e7ec] text-slate-500 text-[10px] font-medium inline-flex items-center gap-1">
                            <Square className="w-2 h-2 fill-current text-slate-400" />
                            Stopped by organizer
                          </span>
                        )}
                      </span>
                      {msg.scenario_updated && (
                        <button type="button" onClick={() => setPanelTab("guide")} className="text-[11px] font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200/80 px-2 py-0.5 rounded-md hover:bg-emerald-100 transition">
                          Guide Updated · Review
                        </button>
                      )}
                    </div>
                    <CitedStepsLog steps={msg.steps} filesChanged={msg.files_changed} onOpenFile={onOpenFile} onOpenDiff={onOpenDiff} />
                    <div className="text-[13px] text-slate-800 leading-relaxed px-0.5">
                      <MarkdownMessage content={msg.content} />
                    </div>
                  </div>
                )
              )
            )}

            {sending && (
              <div className="rounded-2xl bg-white border border-indigo-200/80 shadow-xs px-3.5 py-3 space-y-2.5">
                <div className="flex items-center justify-between gap-2.5">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="relative flex h-2.5 w-2.5 shrink-0">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-indigo-400 opacity-75" />
                      <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-indigo-600" />
                    </span>
                    <span className="text-[11px] font-semibold text-indigo-700 inline-flex items-center gap-1 shrink-0">
                      {activeRunMode === "agent" ? (
                        <Code2 className="w-3.5 h-3.5 text-indigo-600" />
                      ) : (
                        <MessageSquare className="w-3.5 h-3.5 text-indigo-600" />
                      )}
                      {activeRunMode === "agent" ? "Coding Agent" : "Chat & Plan"}
                    </span>
                    <span className="text-slate-300 shrink-0">·</span>
                    <span
                      title={streamingStatus}
                      className="text-xs font-medium text-slate-700 truncate"
                    >
                      {streamingStatus ||
                        (activeRunMode === "agent"
                          ? "Working in staged workspace..."
                          : "Inspecting workspace...")}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={handleStopRun}
                    title="Stop agent run"
                    className="px-2.5 py-1 rounded-full bg-slate-50 hover:bg-rose-50 text-slate-700 hover:text-rose-700 border border-[#e4e7ec] hover:border-rose-200 text-[11px] font-medium inline-flex items-center gap-1.5 shrink-0 transition"
                  >
                    <Square className="w-2.5 h-2.5 fill-current" />
                    Stop
                  </button>
                </div>

                {(streamingSteps.length > 0 || streamingFilesChanged.length > 0) && (
                  <CitedStepsLog
                    steps={streamingSteps}
                    filesChanged={streamingFilesChanged}
                    onOpenFile={onOpenFile}
                    onOpenDiff={onOpenDiff}
                  />
                )}

                {streamingText ? (
                  <div className="text-[13px] text-slate-800 leading-relaxed px-0.5">
                    <MarkdownMessage content={streamingText} />
                    <span
                      aria-hidden="true"
                      className="inline-block w-2 h-2 rounded-full bg-indigo-500 animate-pulse ml-1 align-middle"
                    />
                  </div>
                ) : (
                  streamingSteps.length === 0 && (
                    <div className="flex items-center gap-2 text-xs text-slate-500 px-0.5">
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-500 shrink-0" />
                      <span>
                        {activeRunMode === "agent"
                          ? "Inspecting files, editing code, running checks, and updating the guide..."
                          : "Read-only planning & architecture Q&A mode..."}
                      </span>
                    </div>
                  )
                )}
              </div>
            )}

            {!sending && stoppedNotice && (
              <div className="rounded-xl bg-slate-100/85 border border-[#e4e7ec] px-3 py-2 text-xs text-slate-600 flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5">
                  <Square className="w-2.5 h-2.5 fill-current text-slate-400 shrink-0" />
                  <span>{stoppedNotice}</span>
                </span>
                <button type="button" onClick={() => setStoppedNotice(null)} title="Dismiss" className="p-0.5 rounded text-slate-400 hover:text-slate-700 transition">
                  <X className="w-3 h-3" />
                </button>
              </div>
            )}

            {error && (
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200/80 text-rose-800 text-xs">{error}</div>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Clean Bottom Modified-Files Strip */}
          {cleanFilesChanged.length > 0 && (
            <div className="px-3 pt-2.5 pb-0.5 bg-white border-t border-[#e4e7ec] shrink-0">
              <div className="rounded-xl bg-[#f8f9fb] border border-[#e4e7ec] px-3 py-2 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-slate-700 inline-flex items-center gap-1.5">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                    {cleanFilesChanged.length} workspace file{cleanFilesChanged.length === 1 ? "" : "s"} modified
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => {
                        setPanelTab("guide");
                        setRequestedGuideSubTab({ tab: "files", nonce: Date.now() });
                      }}
                      className="px-2 py-0.5 rounded-md bg-white hover:bg-indigo-50 border border-[#e4e7ec] hover:border-indigo-200 text-[11px] font-medium text-slate-700 hover:text-indigo-700 inline-flex items-center gap-1 transition"
                    >
                      <BookOpen className="w-3 h-3" />
                      Guide
                    </button>
                    <button
                      type="button"
                      onClick={onOpenDiff}
                      className="px-2 py-0.5 rounded-md bg-white hover:bg-indigo-50 border border-[#e4e7ec] hover:border-indigo-200 text-[11px] font-medium text-indigo-700 inline-flex items-center gap-1 transition"
                    >
                      <GitCompare className="w-3 h-3" />
                      Full Diff
                    </button>
                  </div>
                </div>
                <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
                  {cleanFilesChanged.map((fp) => (
                    <button
                      key={fp}
                      type="button"
                      onClick={() => onOpenFile(fp)}
                      title={`Open ${fp}`}
                      className="px-2 py-0.5 rounded-md bg-white border border-[#e4e7ec] hover:border-indigo-300 text-slate-700 hover:text-indigo-700 font-mono text-[10px] whitespace-nowrap transition shrink-0"
                    >
                      {fp}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Clean Rounded Bottom Composer */}
          <div className={`px-3 pb-3 bg-white shrink-0 space-y-2 ${cleanFilesChanged.length > 0 ? "pt-2" : "pt-3 border-t border-[#e4e7ec]"}`}>
            {activeFileLabel && (
              <div className="flex items-center px-1">
                <span title={activeEditorFile ?? undefined} className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-[#f4f6f9] border border-[#e4e7ec] text-[11px] text-slate-600 max-w-full truncate">
                  <FileCode2 className="w-3 h-3 text-indigo-500 shrink-0" />
                  <span className="text-slate-400">Context:</span>
                  <span className="font-mono font-medium text-slate-700 truncate">{activeFileLabel}</span>
                </span>
              </div>
            )}
            <div className="rounded-xl border border-[#d0d5dd] bg-[#fafbfc] focus-within:bg-white focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/15 transition overflow-hidden">
              <textarea
                ref={composerRef}
                rows={3}
                value={input}
                disabled={sending}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    sendMessage();
                  }
                }}
                placeholder={mode === "agent" ? "Describe what to build, edit, or inject into this workspace..." : "Ask a question, review files, or plan your assessment scenario..."}
                className="w-full px-3.5 pt-2.5 pb-1.5 text-[13px] bg-transparent text-slate-900 placeholder:text-slate-400 focus:outline-none resize-none leading-relaxed"
              />
              <div className="px-2.5 py-2 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <div className="inline-flex items-center p-0.5 rounded-lg bg-slate-200/60 text-xs">
                    <button type="button" onClick={() => setMode("agent")} className={`px-2.5 py-1 rounded-md inline-flex items-center gap-1.5 transition ${mode === "agent" ? "bg-white text-slate-900 shadow-sm font-medium" : "text-slate-600 hover:text-slate-900"}`}>
                      <Code2 className="w-3.5 h-3.5 text-indigo-600" />
                      Coding Agent
                    </button>
                    <button type="button" onClick={() => setMode("chat")} className={`px-2.5 py-1 rounded-md inline-flex items-center gap-1.5 transition ${mode === "chat" ? "bg-white text-slate-900 shadow-sm font-medium" : "text-slate-600 hover:text-slate-900"}`}>
                      <MessageSquare className="w-3.5 h-3.5 text-slate-500" />
                      Chat &amp; Plan
                    </button>
                  </div>

                  {/* Live Model Selector */}
                  <select
                    aria-label="Select Gemini model"
                    title="Choose model for this turn (discovered live from your API key)"
                    value={selectedModel}
                    disabled={sending}
                    onChange={(e) => handleModelChange(e.target.value)}
                    className="h-7 max-w-[165px] px-2 rounded-lg bg-white border border-[#e4e7ec] hover:border-indigo-300 text-[11px] font-medium text-slate-700 focus:outline-none focus:border-indigo-500 transition truncate"
                  >
                    <option value="">
                      Auto ({mode === "agent" ? recommendedCodingModel : "fast chat"})
                    </option>
                    {availableModels.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.id}
                      </option>
                    ))}
                  </select>

                  {/* Orchestrator Task Focus Selector (Coding Agent Mode) */}
                  {mode === "agent" && (
                    <select
                      aria-label="Orchestrator task focus"
                      title="Steer Coding Agent focus or leave on Auto Orchestrator for any engineering task"
                      value={taskMode}
                      disabled={sending}
                      onChange={(e) => setTaskMode(e.target.value as OrganizerTaskMode)}
                      className="h-7 max-w-[150px] px-2 rounded-lg bg-white border border-[#e4e7ec] hover:border-indigo-300 text-[11px] font-medium text-slate-700 focus:outline-none focus:border-indigo-500 transition truncate"
                    >
                      {TASK_MODE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
                {sending ? (
                  <button type="button" onClick={handleStopRun} title="Stop current run" className="px-3 py-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200/90 text-xs font-medium inline-flex items-center gap-1.5 transition shrink-0">
                    <Square className="w-3 h-3 fill-current" />
                    Stop
                  </button>
                ) : (
                  <button type="button" disabled={!input.trim()} onClick={() => sendMessage()} className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-35 text-white text-xs font-medium inline-flex items-center gap-1.5 transition shrink-0">
                    <Send className="w-3.5 h-3.5" />
                    Send
                  </button>
                )}
              </div>
            </div>
          </div>
        </>
      ) : panelTab === "guide" ? (
        <AssessmentDossierTab
          assessmentId={assessmentId}
          dossier={dossier}
          problemStatementMd={problemStatementMd}
          incidentDiff={incidentDiff}
          filesChanged={cleanFilesChanged}
          incidentTicket={incidentTicket}
          groundTruth={groundTruth}
          requestedSubTab={requestedGuideSubTab}
          onOpenFile={onOpenFile}
          onOpenDiff={onOpenDiff}
          onProblemStatementSaved={onProblemStatementSaved}
          onAskAgentToBuildScenario={() => {
            const starter = hasProjectFiles ? STARTER_PROMPTS[1] : STARTER_PROMPTS[0];
            populateComposer(starter.prompt, starter.mode);
          }}
        />
      ) : (
        <WorkspaceMemoryTab
          assessmentId={assessmentId}
          memory={memory}
          metrics={metrics}
          loading={loadingMemory}
          onOpenFile={onOpenFile}
          onMemoryUpdated={(nextMem, nextMetrics) => {
            setMemory(nextMem);
            if (nextMetrics) setMetrics(nextMetrics);
          }}
        />
      )}
    </div>
  );
};
