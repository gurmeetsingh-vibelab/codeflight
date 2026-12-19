import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Brain,
  CheckCircle2,
  FileCode2,
  Layers,
  ListTodo,
  Loader2,
  Pin,
  Plus,
  RotateCcw,
  Save,
  Shield,
  X
} from "lucide-react";
import {
  ContextMetrics,
  resetWorkspaceAgentMemory,
  updateWorkspaceAgentMemory,
  WorkspaceGuardrails,
  WorkspaceMemoryState
} from "../../api/organizerApi";
import { isEphemeralDiffPath } from "./DiffViewerPanel";

export const DEFAULT_GUARDRAILS: WorkspaceGuardrails = {
  enforce_no_syntax_errors: true,
  enforce_hidden_test_isolation: true,
  enforce_natural_language_brief: true,
  custom_rules: []
};

export const EMPTY_MEMORY_STATE: WorkspaceMemoryState = {
  rolling_summary: "",
  pinned_decisions: [],
  active_files_context: [],
  architecture_notes: [],
  open_issues: [],
  scenario_state_summary: "",
  compaction_count: 0,
  guardrails: DEFAULT_GUARDRAILS,
  total_turns_archived: 0,
  updated_at: ""
};

export function normalizeWorkspaceMemory(
  loaded?: Partial<WorkspaceMemoryState> | null
): WorkspaceMemoryState {
  if (!loaded) return EMPTY_MEMORY_STATE;
  return {
    rolling_summary: loaded.rolling_summary ?? "",
    pinned_decisions: Array.isArray(loaded.pinned_decisions) ? loaded.pinned_decisions : [],
    active_files_context: Array.isArray(loaded.active_files_context)
      ? loaded.active_files_context
      : [],
    architecture_notes: Array.isArray(loaded.architecture_notes) ? loaded.architecture_notes : [],
    open_issues: Array.isArray(loaded.open_issues) ? loaded.open_issues : [],
    scenario_state_summary: loaded.scenario_state_summary ?? "",
    compaction_count: loaded.compaction_count ?? 0,
    guardrails: {
      enforce_no_syntax_errors: loaded.guardrails?.enforce_no_syntax_errors ?? true,
      enforce_hidden_test_isolation: loaded.guardrails?.enforce_hidden_test_isolation ?? true,
      enforce_natural_language_brief: loaded.guardrails?.enforce_natural_language_brief ?? true,
      custom_rules: Array.isArray(loaded.guardrails?.custom_rules)
        ? loaded.guardrails.custom_rules
        : []
    },
    total_turns_archived: loaded.total_turns_archived ?? 0,
    updated_at: loaded.updated_at ?? ""
  };
}

interface Props {
  assessmentId: string;
  memory: WorkspaceMemoryState;
  metrics: ContextMetrics | null;
  loading: boolean;
  onOpenFile: (path: string) => void;
  onMemoryUpdated: (memory: WorkspaceMemoryState, metrics?: ContextMetrics) => void;
}

function utilizationColors(pct: number): {
  bar: string;
  badge: string;
} {
  if (pct > 85) {
    return {
      bar: "bg-rose-500",
      badge: "bg-rose-50 text-rose-700 border-rose-200/80"
    };
  }
  if (pct >= 65) {
    return {
      bar: "bg-amber-500",
      badge: "bg-amber-50 text-amber-700 border-amber-200/80"
    };
  }
  return {
    bar: "bg-emerald-500",
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200/80"
  };
}

export const WorkspaceMemoryTab: React.FC<Props> = ({
  assessmentId,
  memory,
  metrics,
  loading,
  onOpenFile,
  onMemoryUpdated
}) => {
  const [rollingSummaryDraft, setRollingSummaryDraft] = useState(memory.rolling_summary);
  const [architectureNotesDraft, setArchitectureNotesDraft] = useState<string[]>(
    memory.architecture_notes
  );
  const [openIssuesDraft, setOpenIssuesDraft] = useState<string[]>(memory.open_issues);
  const [pinnedDecisionsDraft, setPinnedDecisionsDraft] = useState<string[]>(
    memory.pinned_decisions
  );
  const [guardrailsDraft, setGuardrailsDraft] = useState<WorkspaceGuardrails>(memory.guardrails);

  const [newArchNoteInput, setNewArchNoteInput] = useState("");
  const [newIssueInput, setNewIssueInput] = useState("");
  const [newPinnedInput, setNewPinnedInput] = useState("");
  const [newRuleInput, setNewRuleInput] = useState("");

  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const dirtyRef = useRef(false);
  const mountedRef = useRef(true);
  const toastTimerRef = useRef<number | null>(null);
  const prevAssessmentIdRef = useRef(assessmentId);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, []);

  const syncDraftsFromMemory = useCallback((mem: WorkspaceMemoryState) => {
    setRollingSummaryDraft(mem.rolling_summary);
    setArchitectureNotesDraft(mem.architecture_notes);
    setOpenIssuesDraft(mem.open_issues);
    setPinnedDecisionsDraft(mem.pinned_decisions);
    setGuardrailsDraft(mem.guardrails);
    setDirty(false);
    dirtyRef.current = false;
  }, []);

  useEffect(() => {
    const assessmentChanged = prevAssessmentIdRef.current !== assessmentId;
    if (assessmentChanged) {
      prevAssessmentIdRef.current = assessmentId;
      setNewArchNoteInput("");
      setNewIssueInput("");
      setNewPinnedInput("");
      setNewRuleInput("");
      setToast(null);
      setError(null);
      syncDraftsFromMemory(memory);
      return;
    }
    if (!dirtyRef.current) {
      syncDraftsFromMemory(memory);
    }
  }, [assessmentId, memory, syncDraftsFromMemory]);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
      toastTimerRef.current = null;
    }, 3200);
  }, []);

  const markDirty = () => {
    setDirty(true);
    dirtyRef.current = true;
    setError(null);
  };

  const addListItem = (
    raw: string,
    list: string[],
    setter: React.Dispatch<React.SetStateAction<string[]>>,
    clearInput: () => void
  ) => {
    const cleaned = raw.trim();
    if (!cleaned) return;
    if (!list.includes(cleaned)) {
      setter((prev) => [...prev, cleaned]);
      markDirty();
    }
    clearInput();
  };

  const removeListItem = (
    index: number,
    setter: React.Dispatch<React.SetStateAction<string[]>>
  ) => {
    setter((prev) => prev.filter((_, idx) => idx !== index));
    markDirty();
  };

  const handleToggleGuardrail = (
    key:
      | "enforce_no_syntax_errors"
      | "enforce_hidden_test_isolation"
      | "enforce_natural_language_brief"
  ) => {
    setGuardrailsDraft((prev) => ({
      ...prev,
      [key]: !prev[key]
    }));
    markDirty();
  };

  const handleAddCustomRule = () => {
    const cleaned = newRuleInput.trim();
    if (!cleaned) return;
    if (!guardrailsDraft.custom_rules.includes(cleaned)) {
      setGuardrailsDraft((prev) => ({
        ...prev,
        custom_rules: [...prev.custom_rules, cleaned]
      }));
      markDirty();
    }
    setNewRuleInput("");
  };

  const handleRemoveCustomRule = (index: number) => {
    setGuardrailsDraft((prev) => ({
      ...prev,
      custom_rules: prev.custom_rules.filter((_, idx) => idx !== index)
    }));
    markDirty();
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);

    const pendingArch = newArchNoteInput.trim();
    const finalArch =
      pendingArch && !architectureNotesDraft.includes(pendingArch)
        ? [...architectureNotesDraft, pendingArch]
        : architectureNotesDraft;

    const pendingIssue = newIssueInput.trim();
    const finalIssues =
      pendingIssue && !openIssuesDraft.includes(pendingIssue)
        ? [...openIssuesDraft, pendingIssue]
        : openIssuesDraft;

    const pendingPinned = newPinnedInput.trim();
    const finalPinned =
      pendingPinned && !pinnedDecisionsDraft.includes(pendingPinned)
        ? [...pinnedDecisionsDraft, pendingPinned]
        : pinnedDecisionsDraft;

    const pendingRule = newRuleInput.trim();
    const finalRules =
      pendingRule && !guardrailsDraft.custom_rules.includes(pendingRule)
        ? [...guardrailsDraft.custom_rules, pendingRule]
        : guardrailsDraft.custom_rules;

    const finalGuardrails: WorkspaceGuardrails = {
      ...guardrailsDraft,
      custom_rules: finalRules
    };

    if (pendingArch) setNewArchNoteInput("");
    if (pendingIssue) setNewIssueInput("");
    if (pendingPinned) setNewPinnedInput("");
    if (pendingRule) setNewRuleInput("");

    try {
      const res = await updateWorkspaceAgentMemory(assessmentId, {
        rolling_summary: rollingSummaryDraft.trim(),
        architecture_notes: finalArch,
        open_issues: finalIssues,
        pinned_decisions: finalPinned,
        guardrails: finalGuardrails
      });
      if (mountedRef.current) {
        const normalized = normalizeWorkspaceMemory(res.memory);
        syncDraftsFromMemory(normalized);
        onMemoryUpdated(normalized, res.metrics);
        showToast("Workspace memory & guardrails saved.");
      }
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Failed to save workspace memory.");
      }
    } finally {
      if (mountedRef.current) setSaving(false);
    }
  };

  const handleReset = async () => {
    setResetting(true);
    setError(null);
    try {
      const res = await resetWorkspaceAgentMemory(assessmentId);
      if (mountedRef.current) {
        setNewArchNoteInput("");
        setNewIssueInput("");
        setNewPinnedInput("");
        setNewRuleInput("");
        const normalized = normalizeWorkspaceMemory(res.memory ?? EMPTY_MEMORY_STATE);
        syncDraftsFromMemory(normalized);
        onMemoryUpdated(normalized, res.metrics);
        showToast("Workspace memory reset to defaults.");
      }
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Failed to reset workspace memory.");
      }
    } finally {
      if (mountedRef.current) setResetting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-xs text-slate-400 gap-2 bg-[#fafbfc]">
        <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
        <span>Loading workspace memory...</span>
      </div>
    );
  }

  const trackedFiles = memory.active_files_context.filter((fp) => !isEphemeralDiffPath(fp));
  const estTokens = metrics?.estimated_context_tokens ?? 0;
  const budgetTokens = metrics?.context_budget_tokens ?? 24000;
  const utilPct = Math.min(100, Math.max(0, Math.round(metrics?.context_utilization_pct ?? 0)));
  const recentWindow = metrics?.recent_turns_in_window ?? 0;
  const compactedTurns = metrics?.archived_turns ?? memory.total_turns_archived;
  const repoFilesCount = metrics?.repo_files_count ?? trackedFiles.length;
  const utilTheme = utilizationColors(utilPct);

  return (
    <div className="flex-1 overflow-y-auto px-4 py-4 space-y-3.5 min-h-0 bg-[#fafbfc]">
      {toast && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200/80 px-3.5 py-2.5 text-xs text-emerald-800 flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-medium">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
            {toast}
          </span>
          <button
            type="button"
            onClick={() => setToast(null)}
            className="p-0.5 rounded text-emerald-600 hover:text-emerald-900 transition"
          >
            <X className="w-3 h-3" />
          </button>
        </div>
      )}

      {error && (
        <div className="rounded-xl bg-rose-50 border border-rose-200/80 px-3.5 py-2.5 text-xs text-rose-700">
          {error}
        </div>
      )}

      {/* 1. Context Window Health Card */}
      <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
            <Activity className="w-3.5 h-3.5 text-indigo-600" />
            Context Window Health
          </div>
          <span
            className={`px-2 py-0.5 rounded-full border font-mono text-[10px] font-semibold ${utilTheme.badge}`}
          >
            {utilPct}% used
          </span>
        </div>

        <div className="space-y-1.5">
          <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-300 ${utilTheme.bar}`}
              style={{ width: `${Math.max(utilPct, estTokens > 0 ? 3 : 0)}%` }}
            />
          </div>
          <div className="flex items-center justify-between text-[11px] text-slate-500">
            <span className="font-mono">
              {estTokens.toLocaleString()} / {budgetTokens.toLocaleString()} tokens
            </span>
            {memory.compaction_count > 0 && (
              <span className="text-slate-400">
                {memory.compaction_count} compaction{memory.compaction_count === 1 ? "" : "s"}
              </span>
            )}
          </div>
        </div>

        <div className="grid grid-cols-3 gap-2 pt-1">
          <div className="rounded-lg bg-[#fafbfc] border border-[#e4e7ec] px-2.5 py-2">
            <div className="text-[10px] text-slate-400 font-medium">Recent Window</div>
            <div className="text-xs font-semibold text-slate-800 mt-0.5">
              {recentWindow} turn{recentWindow === 1 ? "" : "s"}
            </div>
          </div>
          <div className="rounded-lg bg-[#fafbfc] border border-[#e4e7ec] px-2.5 py-2">
            <div className="text-[10px] text-slate-400 font-medium">Compacted</div>
            <div className="text-xs font-semibold text-slate-800 mt-0.5">
              {compactedTurns} turn{compactedTurns === 1 ? "" : "s"}
            </div>
          </div>
          <div className="rounded-lg bg-[#fafbfc] border border-[#e4e7ec] px-2.5 py-2">
            <div className="text-[10px] text-slate-400 font-medium">Repo Files</div>
            <div className="text-xs font-semibold text-slate-800 mt-0.5">{repoFilesCount}</div>
          </div>
        </div>
      </section>

      {/* 2. Structured Working Memory */}
      <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-4 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
            <Brain className="w-3.5 h-3.5 text-indigo-600" />
            Structured Working Memory
          </div>
          {memory.scenario_state_summary && (
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200/80 text-emerald-700 text-[10px] font-medium truncate max-w-[160px]">
              Scenario Active
            </span>
          )}
        </div>

        {/* Rolling Context Summary */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="rolling-summary-input"
              className="text-[11px] font-semibold text-slate-700"
            >
              Rolling Context Summary
            </label>
            <span className="text-[10px] text-slate-400">
              {compactedTurns} archived turn{compactedTurns === 1 ? "" : "s"}
            </span>
          </div>
          <textarea
            id="rolling-summary-input"
            rows={4}
            value={rollingSummaryDraft}
            onChange={(e) => {
              setRollingSummaryDraft(e.target.value);
              markDirty();
            }}
            placeholder="Automatically compacts older turns beyond the 8-turn live window. You can also write or refine high-level notes here."
            className="saas-input w-full px-3 py-2 text-xs leading-relaxed resize-y"
          />
          {!rollingSummaryDraft.trim() && (
            <p className="text-[11px] text-slate-400 leading-snug">
              Automatically compacts older turns beyond the 8-turn live window.
            </p>
          )}
        </div>

        {/* Architecture Notes */}
        <div className="space-y-2 pt-3 border-t border-slate-100">
          <div className="flex items-center justify-between gap-2">
            <div className="text-[11px] font-semibold text-slate-700 flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5 text-slate-400" />
              Architecture Notes
            </div>
            <span className="text-[10px] text-slate-400">{architectureNotesDraft.length}</span>
          </div>

          <div className="flex items-center gap-1.5">
            <input
              type="text"
              value={newArchNoteInput}
              onChange={(e) => setNewArchNoteInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addListItem(
                    newArchNoteInput,
                    architectureNotesDraft,
                    setArchitectureNotesDraft,
                    () => setNewArchNoteInput("")
                  );
                }
              }}
              placeholder='e.g. "FastAPI app with in-memory ledger store"'
              className="saas-input flex-1 min-w-0 px-2.5 py-1.5 text-xs"
            />
            <button
              type="button"
              disabled={!newArchNoteInput.trim()}
              onClick={() =>
                addListItem(
                  newArchNoteInput,
                  architectureNotesDraft,
                  setArchitectureNotesDraft,
                  () => setNewArchNoteInput("")
                )
              }
              className="px-2.5 py-1.5 rounded-lg bg-[#f8f9fb] hover:bg-indigo-50 disabled:opacity-40 text-slate-700 hover:text-indigo-700 border border-[#e4e7ec] hover:border-indigo-200 text-xs font-medium inline-flex items-center gap-1 shrink-0 transition"
            >
              <Plus className="w-3.5 h-3.5" />
              Add
            </button>
          </div>

          {architectureNotesDraft.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {architectureNotesDraft.map((note, idx) => (
                <span
                  key={`${note}-${idx}`}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#f8f9fb] border border-[#e4e7ec] text-xs text-slate-700 max-w-full"
                >
                  <span className="break-words">{note}</span>
                  <button
                    type="button"
                    onClick={() => removeListItem(idx, setArchitectureNotesDraft)}
                    title="Remove architecture note"
                    className="p-0.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50 shrink-0 transition"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-slate-400">
              Key project structure facts discovered during longer sessions appear here.
            </p>
          )}
        </div>

        {/* Open Issues / Next Steps */}
        <div className="space-y-2 pt-3 border-t border-slate-100">
          <div className="flex items-center justify-between gap-2">
            <div className="text-[11px] font-semibold text-slate-700 flex items-center gap-1.5">
              <ListTodo className="w-3.5 h-3.5 text-slate-400" />
              Open Issues / Next Steps
            </div>
            <span className="text-[10px] text-slate-400">{openIssuesDraft.length}</span>
          </div>

          <div className="flex items-center gap-1.5">
            <input
              type="text"
              value={newIssueInput}
              onChange={(e) => setNewIssueInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addListItem(newIssueInput, openIssuesDraft, setOpenIssuesDraft, () =>
                    setNewIssueInput("")
                  );
                }
              }}
              placeholder='e.g. "Add concurrency edge-case hidden test"'
              className="saas-input flex-1 min-w-0 px-2.5 py-1.5 text-xs"
            />
            <button
              type="button"
              disabled={!newIssueInput.trim()}
              onClick={() =>
                addListItem(newIssueInput, openIssuesDraft, setOpenIssuesDraft, () =>
                  setNewIssueInput("")
                )
              }
              className="px-2.5 py-1.5 rounded-lg bg-[#f8f9fb] hover:bg-indigo-50 disabled:opacity-40 text-slate-700 hover:text-indigo-700 border border-[#e4e7ec] hover:border-indigo-200 text-xs font-medium inline-flex items-center gap-1 shrink-0 transition"
            >
              <Plus className="w-3.5 h-3.5" />
              Add
            </button>
          </div>

          {openIssuesDraft.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {openIssuesDraft.map((issue, idx) => (
                <span
                  key={`${issue}-${idx}`}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-50/60 border border-amber-200/70 text-xs text-slate-700 max-w-full"
                >
                  <span className="break-words">{issue}</span>
                  <button
                    type="button"
                    onClick={() => removeListItem(idx, setOpenIssuesDraft)}
                    title="Remove open issue"
                    className="p-0.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50 shrink-0 transition"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-slate-400">
              Track follow-up improvements or remaining authoring tasks.
            </p>
          )}
        </div>
      </section>

      {/* 3. Tracked Active Workspace Files */}
      <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
            <FileCode2 className="w-3.5 h-3.5 text-indigo-600" />
            Tracked Active Workspace Files
          </div>
          <span className="text-[10px] font-medium text-slate-400">
            {trackedFiles.length} synced
          </span>
        </div>

        {trackedFiles.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {trackedFiles.map((fp) => (
              <button
                key={fp}
                type="button"
                onClick={() => onOpenFile(fp)}
                title={`Open ${fp}`}
                className="px-2.5 py-1 rounded-lg bg-[#fafbfc] border border-[#e4e7ec] hover:bg-indigo-50/60 hover:border-indigo-300 text-slate-700 hover:text-indigo-700 font-mono text-[11px] inline-flex items-center gap-1.5 transition"
              >
                <FileCode2 className="w-3 h-3 text-indigo-500 shrink-0" />
                {fp}
              </button>
            ))}
          </div>
        ) : (
          <p className="text-[11px] text-slate-400 leading-relaxed">
            Files you edit or the Workspace Agent inspects are automatically tracked and synced with
            the repository.
          </p>
        )}
      </section>

      {/* 4. Pinned Organizer Decisions */}
      <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
            <Pin className="w-3.5 h-3.5 text-indigo-600" />
            Pinned Organizer Decisions
          </div>
          <span className="text-[10px] font-medium text-slate-400">Survives repo resets</span>
        </div>

        <div className="flex items-center gap-1.5">
          <input
            type="text"
            value={newPinnedInput}
            onChange={(e) => setNewPinnedInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addListItem(newPinnedInput, pinnedDecisionsDraft, setPinnedDecisionsDraft, () =>
                  setNewPinnedInput("")
                );
              }
            }}
            placeholder='e.g. "Use Python 3.12 with pytest" or "Target Senior SDE"'
            className="saas-input flex-1 min-w-0 px-2.5 py-1.5 text-xs"
          />
          <button
            type="button"
            disabled={!newPinnedInput.trim()}
            onClick={() =>
              addListItem(newPinnedInput, pinnedDecisionsDraft, setPinnedDecisionsDraft, () =>
                setNewPinnedInput("")
              )
            }
            className="px-2.5 py-1.5 rounded-lg bg-[#f8f9fb] hover:bg-indigo-50 disabled:opacity-40 text-slate-700 hover:text-indigo-700 border border-[#e4e7ec] hover:border-indigo-200 text-xs font-medium inline-flex items-center gap-1 shrink-0 transition"
          >
            <Plus className="w-3.5 h-3.5" />
            Add
          </button>
        </div>

        {pinnedDecisionsDraft.length > 0 ? (
          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {pinnedDecisionsDraft.map((decision, idx) => (
              <span
                key={`${decision}-${idx}`}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-indigo-50/50 border border-indigo-200/70 text-xs text-slate-800 max-w-full"
              >
                <span className="break-words">{decision}</span>
                <button
                  type="button"
                  onClick={() => removeListItem(idx, setPinnedDecisionsDraft)}
                  title="Remove pinned decision"
                  className="p-0.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50 shrink-0 transition"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
        ) : (
          <p className="text-[11px] text-slate-400 leading-relaxed">
            Pin language requirements, role expectations, or constraints so they stay active on every
            turn even if you replace the project files.
          </p>
        )}
      </section>

      {/* 5. Workspace Guardrails */}
      <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
            <Shield className="w-3.5 h-3.5 text-indigo-600" />
            Workspace Guardrails
          </div>
          <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200/80 text-emerald-700 text-[10px] font-semibold">
            Enforced in tools
          </span>
        </div>

        <div className="space-y-2">
          {(
            [
              {
                key: "enforce_no_syntax_errors",
                label: "Prevent Syntax Errors",
                desc: "Require engineered defects to parse, compile, and start cleanly."
              },
              {
                key: "enforce_hidden_test_isolation",
                label: "Isolate Hidden Verification Tests",
                desc: "Keep private grading checks and solution keys out of candidate repos."
              },
              {
                key: "enforce_natural_language_brief",
                label: "Natural-Language Problem Briefs",
                desc: "Automatically detect and remove file paths or code spoilers from briefs."
              }
            ] as const
          ).map((item) => {
            const enabled = guardrailsDraft[item.key];
            return (
              <div
                key={item.key}
                className="rounded-lg bg-[#fafbfc] border border-[#e4e7ec] px-3 py-2.5 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-xs font-medium text-slate-800">{item.label}</span>
                    {enabled && (
                      <span className="px-1.5 py-0 rounded bg-white border border-slate-200/80 text-[9px] font-medium text-slate-500">
                        Enforced in tools
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-500 leading-snug mt-0.5">{item.desc}</div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={enabled}
                  aria-label={item.label}
                  onClick={() => handleToggleGuardrail(item.key)}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border transition-colors ${
                    enabled
                      ? "bg-indigo-600 border-indigo-600"
                      : "bg-slate-200 border-slate-300/80"
                  }`}
                >
                  <span
                    className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow-sm transition-transform ${
                      enabled ? "translate-x-4" : "translate-x-0.5"
                    }`}
                  />
                </button>
              </div>
            );
          })}
        </div>

        {/* Custom Rules */}
        <div className="space-y-2 pt-2.5 border-t border-slate-100">
          <div className="text-[11px] font-semibold text-slate-600">Custom Guardrail Rules</div>
          <div className="flex items-center gap-1.5">
            <input
              type="text"
              value={newRuleInput}
              onChange={(e) => setNewRuleInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleAddCustomRule();
                }
              }}
              placeholder='e.g. "Do not modify Dockerfile" or "Keep external APIs mocked"'
              className="saas-input flex-1 min-w-0 px-2.5 py-1.5 text-xs"
            />
            <button
              type="button"
              onClick={handleAddCustomRule}
              disabled={!newRuleInput.trim()}
              className="px-2.5 py-1.5 rounded-lg bg-[#f8f9fb] hover:bg-indigo-50 disabled:opacity-40 text-slate-700 hover:text-indigo-700 border border-[#e4e7ec] hover:border-indigo-200 text-xs font-medium inline-flex items-center gap-1 shrink-0 transition"
            >
              <Plus className="w-3.5 h-3.5" />
              Add
            </button>
          </div>

          {guardrailsDraft.custom_rules.length > 0 ? (
            <div className="space-y-1.5">
              {guardrailsDraft.custom_rules.map((rule, idx) => (
                <div
                  key={`${rule}-${idx}`}
                  className="rounded-lg bg-[#fafbfc] border border-[#e4e7ec] px-2.5 py-1.5 text-xs text-slate-700 flex items-center justify-between gap-2"
                >
                  <span className="break-words min-w-0">{rule}</span>
                  <button
                    type="button"
                    onClick={() => handleRemoveCustomRule(idx)}
                    title="Remove custom guardrail rule"
                    className="p-0.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50 shrink-0 transition"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Add workspace-specific rules the agent must obey during edits and scenario authoring.
            </p>
          )}
        </div>
      </section>

      {/* 6. Save Memory & Reset Defaults Action Bar */}
      <div className="rounded-xl bg-white border border-[#e4e7ec] p-3 flex items-center justify-between gap-2 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <button
          type="button"
          onClick={handleReset}
          disabled={resetting || saving}
          className="px-3 py-1.5 rounded-lg bg-white hover:bg-rose-50 disabled:opacity-40 text-slate-600 hover:text-rose-700 border border-[#e4e7ec] hover:border-rose-200 text-xs font-medium inline-flex items-center gap-1.5 transition"
        >
          {resetting ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <RotateCcw className="w-3.5 h-3.5" />
          )}
          {resetting ? "Resetting..." : "Reset Defaults"}
        </button>

        <button
          type="button"
          onClick={handleSave}
          disabled={saving || resetting}
          className="px-3.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-40 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition"
        >
          {saving ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Save className="w-3.5 h-3.5" />
          )}
          {saving ? "Saving..." : dirty ? "Save Memory *" : "Save Memory"}
        </button>
      </div>
    </div>
  );
};
