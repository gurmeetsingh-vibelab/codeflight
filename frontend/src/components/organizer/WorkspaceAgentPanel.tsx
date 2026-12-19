import React, { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  Code2,
  Eye,
  FileCode2,
  FileEdit,
  FilePlus2,
  FileText,
  FolderSearch,
  GitCompare,
  KeyRound,
  Loader2,
  MessageSquare,
  PanelRightClose,
  Pencil,
  Save,
  Search,
  Send,
  ShieldAlert,
  Sparkles,
  Terminal,
  Trash2,
  Wrench
} from "lucide-react";
import {
  AgentStepCitation,
  chatWithWorkspaceAgent,
  clearWorkspaceAgentHistory,
  getWorkspaceAgentHistory,
  OrganizerAgentChatResponse,
  OrganizerAgentMessage,
  OrganizerAgentMode,
  updateAssessmentPolicy
} from "../../api/organizerApi";
import { GroundTruthIncident, IncidentTicket } from "../../types/schemas";
import { MarkdownMessage } from "../ide/MarkdownMessage";

interface Props {
  assessmentId: string;
  hasProjectFiles: boolean;
  problemStatementMd: string;
  incidentDiff: string;
  filesChanged: string[];
  incidentTicket: IncidentTicket | null;
  groundTruth: GroundTruthIncident | null;
  onOpenFile: (path: string) => void;
  onOpenDiff: () => void;
  onAgentAppliedChanges: (response: OrganizerAgentChatResponse) => void;
  onProblemStatementSaved: (nextMd: string) => void;
  onCollapse: () => void;
}

const STARTER_PROMPTS: Array<{
  label: string;
  mode: OrganizerAgentMode;
  prompt: string;
}> = [
  {
    label: "Build a sample project with realistic bugs",
    mode: "agent",
    prompt:
      "Build a clean multi-file project with unit tests, inject 1-2 realistic non-syntax production bugs, verify with tests, and author a natural-language candidate problem statement plus private hidden verification tests."
  },
  {
    label: "Inject a realistic production bug into this repo",
    mode: "agent",
    prompt:
      "Inspect the files in this repository, inject a subtle production defect (no syntax errors), verify the behavior, and write a clear natural-language candidate problem statement and private hidden verification suite."
  },
  {
    label: "Draft or refine the candidate problem statement",
    mode: "agent",
    prompt:
      "Review this workspace and write a crisp, natural-language candidate problem statement describing the observed customer/system issue and expected outcomes without leaking code spoilers."
  },
  {
    label: "Review repo & brainstorm scenarios",
    mode: "chat",
    prompt:
      "Inspect this workspace and suggest 3 realistic engineering assessment scenarios tailored to this codebase."
  }
];

function isEphemeralPath(path: string): boolean {
  const low = path.replace(/\\/g, "/").toLowerCase();
  return (
    low.includes("__pycache__/") ||
    low.includes(".pytest_cache/") ||
    low.endsWith(".pyc") ||
    low.endsWith(".pyo")
  );
}

function stepIcon(action: string): React.ReactNode {
  switch (action) {
    case "LIST_FILES":
      return <FolderSearch className="w-3.5 h-3.5 text-slate-400 shrink-0" />;
    case "READ_FILE":
      return <Eye className="w-3.5 h-3.5 text-sky-600 shrink-0" />;
    case "SEARCH_CODE":
      return <Search className="w-3.5 h-3.5 text-indigo-500 shrink-0" />;
    case "CREATE_FILE":
      return <FilePlus2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />;
    case "EDIT_FILE":
      return <FileEdit className="w-3.5 h-3.5 text-amber-600 shrink-0" />;
    case "DELETE_FILE":
      return <Trash2 className="w-3.5 h-3.5 text-rose-600 shrink-0" />;
    case "RUN_TESTS":
      return <Terminal className="w-3.5 h-3.5 text-violet-600 shrink-0" />;
    case "SCENARIO_SAVED":
      return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />;
    default:
      return <Sparkles className="w-3.5 h-3.5 text-indigo-500 shrink-0" />;
  }
}

const CitedStepsLog: React.FC<{
  steps: AgentStepCitation[];
  filesChanged: string[];
  onOpenFile: (path: string) => void;
  onOpenDiff: () => void;
}> = ({ steps, filesChanged, onOpenFile, onOpenDiff }) => {
  const [expanded, setExpanded] = useState(true);
  const [openDetails, setOpenDetails] = useState<Record<number, boolean>>({});

  const cleanFiles = filesChanged.filter((fp) => !isEphemeralPath(fp));
  if (steps.length === 0 && cleanFiles.length === 0) return null;

  return (
    <div className="rounded-lg bg-[#f7f8fa] border border-slate-200/70 overflow-hidden mb-2.5">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="w-full px-3 py-2 flex items-center justify-between gap-2 text-xs text-slate-600 hover:bg-slate-100/70 transition"
      >
        <span className="inline-flex items-center gap-1.5 min-w-0">
          {expanded ? (
            <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          ) : (
            <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          )}
          <Wrench className="w-3 h-3 text-indigo-600 shrink-0" />
          <span className="truncate font-medium text-slate-800">
            {steps.length} cited step{steps.length === 1 ? "" : "s"}
          </span>
          {cleanFiles.length > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 text-[11px] font-medium">
              {cleanFiles.length} file{cleanFiles.length === 1 ? "" : "s"}
            </span>
          )}
        </span>
      </button>

      {expanded && (
        <div className="px-3 pb-2.5 pt-1 space-y-1 border-t border-slate-200/60">
          {steps.map((step) => {
            const hasDetail = Boolean(step.detail && step.detail.trim());
            const detailOpen = Boolean(openDetails[step.step_index]);
            const clickableTarget =
              step.target_path && !isEphemeralPath(step.target_path) ? step.target_path : null;
            return (
              <div
                key={step.step_index}
                className="rounded-md px-2 py-1.5 hover:bg-white/90 transition text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="mt-0.5">{stepIcon(step.action)}</span>
                    <div className="min-w-0">
                      <div className="text-slate-700 leading-snug break-words">{step.summary}</div>
                      {clickableTarget && (
                        <button
                          type="button"
                          onClick={() => onOpenFile(clickableTarget)}
                          className="mt-0.5 inline-flex items-center gap-1 font-mono text-[11px] text-indigo-600 hover:text-indigo-800 hover:underline"
                        >
                          <FileCode2 className="w-3 h-3" />
                          {clickableTarget}
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {(step.lines_added > 0 || step.lines_removed > 0) && (
                      <span className="font-mono text-[11px] text-slate-500">
                        <span className="text-emerald-700">+{step.lines_added}</span>
                        {step.lines_removed > 0 && (
                          <span className="text-rose-600 ml-1">-{step.lines_removed}</span>
                        )}
                      </span>
                    )}
                    {hasDetail && (
                      <button
                        type="button"
                        onClick={() =>
                          setOpenDetails((prev) => ({
                            ...prev,
                            [step.step_index]: !prev[step.step_index]
                          }))
                        }
                        className="text-[11px] font-medium text-slate-400 hover:text-slate-700"
                      >
                        {detailOpen ? "Hide" : "Log"}
                      </button>
                    )}
                  </div>
                </div>
                {hasDetail && detailOpen && (
                  <pre className="mt-1.5 p-2 rounded-md bg-white border border-slate-200/70 text-[11px] font-mono text-slate-600 whitespace-pre-wrap overflow-x-auto max-h-36">
                    {step.detail}
                  </pre>
                )}
              </div>
            );
          })}

          {cleanFiles.length > 0 && (
            <div className="pt-2 mt-1 border-t border-slate-200/60 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1.5">
                {cleanFiles.map((fp) => (
                  <button
                    key={fp}
                    type="button"
                    onClick={() => onOpenFile(fp)}
                    className="px-2 py-0.5 rounded bg-white border border-slate-200/80 text-slate-700 hover:text-indigo-700 hover:border-indigo-300 font-mono text-[11px] transition"
                  >
                    {fp}
                  </button>
                ))}
              </div>
              <button
                type="button"
                onClick={onOpenDiff}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1"
              >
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

export const WorkspaceAgentPanel: React.FC<Props> = ({
  assessmentId,
  hasProjectFiles,
  problemStatementMd,
  incidentDiff,
  filesChanged,
  incidentTicket,
  groundTruth,
  onOpenFile,
  onOpenDiff,
  onAgentAppliedChanges,
  onProblemStatementSaved,
  onCollapse
}) => {
  const [panelTab, setPanelTab] = useState<"agent" | "summary">("agent");
  const [mode, setMode] = useState<OrganizerAgentMode>("agent");
  const [messages, setMessages] = useState<OrganizerAgentMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editingProblem, setEditingProblem] = useState(false);
  const [problemDraft, setProblemDraft] = useState(problemStatementMd);
  const [savingProblem, setSavingProblem] = useState(false);

  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setProblemDraft(problemStatementMd);
  }, [problemStatementMd]);

  useEffect(() => {
    let active = true;
    setLoadingHistory(true);
    getWorkspaceAgentHistory(assessmentId)
      .then((hist) => {
        if (active) setMessages(hist);
      })
      .catch(() => {
        if (active) setMessages([]);
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, [assessmentId]);

  useEffect(() => {
    if (panelTab === "agent") {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, sending, panelTab]);

  const sendMessage = async (textOverride?: string, modeOverride?: OrganizerAgentMode) => {
    const prompt = (textOverride ?? input).trim();
    const activeMode = modeOverride ?? mode;
    if (!prompt || sending) return;

    setSending(true);
    setError(null);
    if (!textOverride) setInput("");

    const optimisticUser: OrganizerAgentMessage = {
      message_id: `tmp-${Date.now()}`,
      role: "user",
      mode: activeMode,
      content: prompt,
      steps: [],
      files_changed: [],
      scenario_updated: false,
      created_at: new Date().toISOString()
    };
    setMessages((prev) => [...prev, optimisticUser]);

    try {
      const res = await chatWithWorkspaceAgent(assessmentId, {
        message: prompt,
        mode: activeMode
      });
      setMessages((prev) => [...prev, res.message]);
      onAgentAppliedChanges(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workspace Agent request failed.");
    } finally {
      setSending(false);
    }
  };

  const handleClearChat = async () => {
    try {
      await clearWorkspaceAgentHistory(assessmentId);
      setMessages([]);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear conversation.");
    }
  };

  const handleSaveProblemStatement = async () => {
    setSavingProblem(true);
    setError(null);
    try {
      const cleaned = problemDraft.trim();
      await updateAssessmentPolicy(assessmentId, { problem_statement_md: cleaned });
      onProblemStatementSaved(cleaned);
      setEditingProblem(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save problem statement.");
    } finally {
      setSavingProblem(false);
    }
  };

  const cleanFilesChanged = filesChanged.filter((fp) => !isEphemeralPath(fp));
  const hasSummaryContent = Boolean(
    problemStatementMd.trim() || incidentTicket || groundTruth || incidentDiff.trim()
  );

  return (
    <div className="h-full bg-white flex flex-col min-h-0">
      {/* Clean IDE-style Header */}
      <div className="h-11 px-3 border-b border-slate-200/70 bg-[#fafbfc] flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-1 min-w-0">
          <button
            type="button"
            onClick={() => setPanelTab("agent")}
            className={`px-2.5 py-1.5 rounded-md text-xs font-medium inline-flex items-center gap-1.5 transition ${
              panelTab === "agent"
                ? "bg-white text-slate-900 shadow-xs ring-1 ring-slate-200/80"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-200/40"
            }`}
          >
            <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
            Workspace Agent
          </button>
          <button
            type="button"
            onClick={() => setPanelTab("summary")}
            className={`px-2.5 py-1.5 rounded-md text-xs font-medium inline-flex items-center gap-1.5 transition ${
              panelTab === "summary"
                ? "bg-white text-slate-900 shadow-xs ring-1 ring-slate-200/80"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-200/40"
            }`}
          >
            <ClipboardList className="w-3.5 h-3.5 text-slate-500" />
            Brief &amp; Diff
            {hasSummaryContent && <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />}
          </button>
        </div>

        <div className="flex items-center gap-0.5 shrink-0">
          {panelTab === "agent" && messages.length > 0 && (
            <button
              type="button"
              onClick={handleClearChat}
              title="Clear conversation"
              className="p-1.5 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-200/50 transition"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={onCollapse}
            title="Hide Workspace Agent Panel"
            className="p-1.5 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-200/50 transition"
          >
            <PanelRightClose className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* TAB 1: WORKSPACE AGENT */}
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
                  <div className="text-sm font-semibold text-slate-900">
                    CodeFlight Workspace Agent
                  </div>
                  <p className="text-[13px] text-slate-500 leading-relaxed">
                    Create project files, inject realistic production defects, run verification
                    checks, and author the candidate problem statement — or switch to{" "}
                    <span className="font-medium text-slate-700">Chat &amp; Plan</span> to ask
                    questions first.
                  </p>
                </div>

                <div className="space-y-2">
                  <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                    Quick Starters
                  </div>
                  <div className="space-y-1.5">
                    {STARTER_PROMPTS.filter(
                      (s) =>
                        hasProjectFiles ||
                        s.label !== "Inject a realistic production bug into this repo"
                    ).map((starter) => (
                      <button
                        key={starter.label}
                        type="button"
                        onClick={() => {
                          setMode(starter.mode);
                          sendMessage(starter.prompt, starter.mode);
                        }}
                        className="w-full text-left px-3 py-2.5 rounded-lg bg-[#f7f8fa] hover:bg-slate-100/90 transition flex items-center justify-between gap-2 group"
                      >
                        <span className="text-[13px] text-slate-700 group-hover:text-slate-900">
                          {starter.label}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-medium shrink-0 ${
                            starter.mode === "agent"
                              ? "bg-indigo-50 text-indigo-700"
                              : "bg-white text-slate-600"
                          }`}
                        >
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
                    <div className="max-w-[88%] rounded-lg bg-slate-900 text-white px-3.5 py-2.5 text-[13px] leading-relaxed">
                      <div className="whitespace-pre-wrap">{msg.content}</div>
                    </div>
                  </div>
                ) : (
                  <div key={msg.message_id} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-medium text-slate-500 inline-flex items-center gap-1.5">
                        {msg.mode === "agent" ? (
                          <Code2 className="w-3.5 h-3.5 text-indigo-600" />
                        ) : (
                          <MessageSquare className="w-3.5 h-3.5 text-slate-400" />
                        )}
                        {msg.mode === "agent" ? "Coding Agent" : "Chat & Plan"}
                      </span>
                      {msg.scenario_updated && (
                        <button
                          type="button"
                          onClick={() => setPanelTab("summary")}
                          className="text-[11px] font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded hover:bg-emerald-100 transition"
                        >
                          Brief Updated · Review
                        </button>
                      )}
                    </div>

                    <CitedStepsLog
                      steps={msg.steps}
                      filesChanged={msg.files_changed}
                      onOpenFile={onOpenFile}
                      onOpenDiff={onOpenDiff}
                    />

                    <div className="text-[13px] text-slate-800 leading-relaxed px-0.5">
                      <MarkdownMessage content={msg.content} />
                    </div>
                  </div>
                )
              )
            )}

            {sending && (
              <div className="rounded-lg bg-indigo-50/60 px-3.5 py-3 text-xs text-indigo-900 flex items-center gap-2.5">
                <Loader2 className="w-4 h-4 animate-spin text-indigo-600 shrink-0" />
                <div>
                  <div className="font-medium">
                    {mode === "agent"
                      ? "Coding Agent is working in your workspace..."
                      : "Inspecting workspace and preparing response..."}
                  </div>
                  <div className="text-[11px] text-indigo-700/80 mt-0.5">
                    {mode === "agent"
                      ? "Editing files, running verification checks, and authoring your report."
                      : "Read-only planning & Q&A mode."}
                  </div>
                </div>
              </div>
            )}

            {error && (
              <div className="p-3 rounded-lg bg-rose-50 text-rose-800 text-xs">{error}</div>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Sleek Fine-Corner Bottom Composer */}
          <div className="p-3 border-t border-slate-200/70 bg-white shrink-0">
            <div className="rounded-lg border border-slate-300/80 bg-[#fafbfc] focus-within:bg-white focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/15 transition overflow-hidden">
              <textarea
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
                placeholder={
                  mode === "agent"
                    ? "Describe what to build, edit, or inject into this workspace..."
                    : "Ask a question, review files, or plan your assessment scenario..."
                }
                className="w-full px-3.5 pt-2.5 pb-1.5 text-[13px] bg-transparent text-slate-900 placeholder:text-slate-400 focus:outline-none resize-none leading-relaxed"
              />
              <div className="px-2.5 py-2 flex items-center justify-between gap-2">
                <div className="inline-flex items-center p-0.5 rounded-md bg-slate-200/60 text-xs">
                  <button
                    type="button"
                    onClick={() => setMode("agent")}
                    className={`px-2.5 py-1 rounded inline-flex items-center gap-1.5 transition ${
                      mode === "agent"
                        ? "bg-white text-slate-900 shadow-xs font-medium"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    <Code2 className="w-3.5 h-3.5 text-indigo-600" />
                    Coding Agent
                  </button>
                  <button
                    type="button"
                    onClick={() => setMode("chat")}
                    className={`px-2.5 py-1 rounded inline-flex items-center gap-1.5 transition ${
                      mode === "chat"
                        ? "bg-white text-slate-900 shadow-xs font-medium"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    <MessageSquare className="w-3.5 h-3.5 text-slate-500" />
                    Chat &amp; Plan
                  </button>
                </div>

                <button
                  type="button"
                  disabled={sending || !input.trim()}
                  onClick={() => sendMessage()}
                  className="px-3 py-1.5 rounded-md bg-slate-900 hover:bg-slate-800 disabled:opacity-35 text-white text-xs font-medium inline-flex items-center gap-1.5 transition"
                >
                  {sending ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Send className="w-3.5 h-3.5" />
                  )}
                  Send
                </button>
              </div>
            </div>
          </div>
        </>
      ) : (
        /* TAB 2: BRIEF, PROBLEM STATEMENT, DIFF & ANSWER KEY */
        <div className="flex-1 overflow-y-auto p-4 space-y-4 min-h-0">
          {/* 1. Candidate Problem Statement (Natural Language, Editable) */}
          <section className="rounded-lg bg-[#f7f8fa] p-3.5 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                <FileText className="w-3.5 h-3.5 text-indigo-600" />
                Candidate Problem Statement
              </div>
              {!editingProblem ? (
                <button
                  type="button"
                  onClick={() => setEditingProblem(true)}
                  className="text-xs font-medium text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1"
                >
                  <Pencil className="w-3 h-3" />
                  Edit
                </button>
              ) : (
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      setProblemDraft(problemStatementMd);
                      setEditingProblem(false);
                    }}
                    className="text-xs text-slate-500 hover:text-slate-800 px-2 py-0.5"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={savingProblem}
                    onClick={handleSaveProblemStatement}
                    className="px-2.5 py-1 rounded-md bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium inline-flex items-center gap-1"
                  >
                    <Save className="w-3 h-3" />
                    {savingProblem ? "Saving..." : "Save"}
                  </button>
                </div>
              )}
            </div>

            {editingProblem ? (
              <textarea
                rows={7}
                value={problemDraft}
                onChange={(e) => setProblemDraft(e.target.value)}
                placeholder="Describe the customer or system problem, expected outcomes, and acceptance criteria in clear language..."
                className="saas-input w-full p-2.5 text-[13px] leading-relaxed"
              />
            ) : problemStatementMd.trim() ? (
              <div className="rounded-md bg-white p-3 text-[13px] text-slate-700 leading-relaxed">
                <MarkdownMessage content={problemStatementMd} />
              </div>
            ) : (
              <p className="text-xs text-slate-500 leading-relaxed">
                No custom problem statement authored yet. Ask the Workspace Agent to generate one or
                click Edit to write it directly.
              </p>
            )}
          </section>

          {/* 2. Modified Files & Diff */}
          <section className="rounded-lg bg-[#f7f8fa] p-3.5 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                <GitCompare className="w-3.5 h-3.5 text-indigo-600" />
                Modified Files &amp; Diff
              </div>
              <button
                type="button"
                onClick={onOpenDiff}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-800"
              >
                Open Diff
              </button>
            </div>
            {cleanFilesChanged.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {cleanFilesChanged.map((fp) => (
                  <button
                    key={fp}
                    type="button"
                    onClick={() => onOpenFile(fp)}
                    className="px-2 py-1 rounded-md bg-white text-slate-700 hover:text-indigo-700 font-mono text-[11px] shadow-xs transition"
                  >
                    {fp}
                  </button>
                ))}
              </div>
            ) : (
              <div className="text-xs text-slate-500">
                No committed diffs yet. Use the Workspace Agent or editor to create or update files.
              </div>
            )}
          </section>

          {/* 3. Candidate Incident Ticket */}
          {incidentTicket && (
            <section className="rounded-lg bg-[#f7f8fa] p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                  <ClipboardList className="w-3.5 h-3.5 text-indigo-600" />
                  Incident Ticket Preview
                </div>
                <span className="px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 font-mono text-[10px] font-semibold">
                  {incidentTicket.severity}
                </span>
              </div>
              <div className="rounded-md bg-white p-3 space-y-2.5 text-[13px]">
                <div className="font-semibold text-slate-900 leading-snug">
                  {incidentTicket.title}
                </div>
                {incidentTicket.observed_symptoms.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[11px] font-medium text-slate-400">Reported Behavior</div>
                    <ul className="list-disc pl-4 space-y-1 text-xs text-slate-700 leading-relaxed">
                      {incidentTicket.observed_symptoms.map((sym, i) => (
                        <li key={i}>{sym}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {incidentTicket.acceptance_criteria.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[11px] font-medium text-slate-400">
                      Acceptance Criteria
                    </div>
                    <ul className="space-y-1 text-xs text-slate-700">
                      {incidentTicket.acceptance_criteria.map((ac, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                          <span>{ac}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* 4. Organizer Answer Key & Hidden Tests */}
          {groundTruth && (
            <section className="rounded-lg bg-indigo-50/45 p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                  <KeyRound className="w-3.5 h-3.5 text-indigo-600" />
                  Answer Key &amp; Hidden Tests
                </div>
                <span className="px-2 py-0.5 rounded bg-white text-indigo-700 text-[10px] font-semibold">
                  Private · Organizer Only
                </span>
              </div>
              <div className="rounded-md bg-white p-3 space-y-3 text-xs">
                <div className="space-y-1">
                  <div className="text-[11px] font-medium text-slate-400">Technical Root Cause</div>
                  <p className="text-slate-800 leading-relaxed">{groundTruth.root_cause_summary}</p>
                </div>

                {groundTruth.defects && groundTruth.defects.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-medium text-slate-400">
                      Injected Defects ({groundTruth.defects.length})
                    </div>
                    {groundTruth.defects.map((d) => (
                      <div key={d.defect_id} className="p-2.5 rounded-md bg-[#f7f8fa] space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900 flex items-center gap-1">
                            <ShieldAlert className="w-3 h-3 text-amber-600 shrink-0" />
                            {d.category}
                          </span>
                          <span className="font-mono text-[10px] text-slate-500 truncate">
                            {d.affected_files.join(", ")}
                          </span>
                        </div>
                        <p className="text-slate-600 leading-relaxed">{d.symptom_description}</p>
                      </div>
                    ))}
                  </div>
                )}

                {groundTruth.hidden_verification_commands &&
                  groundTruth.hidden_verification_commands.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-medium text-slate-400 flex items-center gap-1">
                        <Terminal className="w-3 h-3" />
                        Hidden Verification Commands ({groundTruth.hidden_verification_commands.length})
                      </div>
                      {groundTruth.hidden_verification_commands.map((cmd) => (
                        <div key={cmd.test_id} className="p-2.5 rounded-md bg-[#f7f8fa] space-y-1">
                          <div className="font-mono font-semibold text-slate-800">
                            {cmd.test_id}
                          </div>
                          <p className="text-slate-600">{cmd.description}</p>
                          <code className="block px-2 py-1 rounded bg-white text-[11px] font-mono text-slate-800 overflow-x-auto">
                            {cmd.command.join(" ")}
                          </code>
                        </div>
                      ))}
                    </div>
                  )}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
};
