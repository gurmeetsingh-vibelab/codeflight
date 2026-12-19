import React, { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  FileCode2,
  RefreshCw,
  RotateCcw,
  Save,
  Sparkles
} from "lucide-react";
import {
  getOrganizerAiStatus,
  listPlatformAgents,
  OrganizerAiStatus,
  resetPlatformAgents,
  updatePlatformAgent
} from "../../api/organizerApi";
import { PlatformAgentCategory, PlatformAgentConfig } from "../../types/organizer";

const MODEL_SUGGESTIONS = ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"];

const CATEGORY_ORDER: Array<{ id: PlatformAgentCategory; label: string }> = [
  { id: "scenario", label: "Scenario & Defect Injection" },
  { id: "observer", label: "Live Observers" },
  { id: "reviewer", label: "Code-Diff & Answer Reviewer" },
  { id: "judge", label: "Evaluation Judges" },
  { id: "synthesizer", label: "Synthesizer" }
];

const CATEGORY_LABEL_MAP: Record<PlatformAgentCategory, string> = {
  scenario: "Scenario & Defect Injection",
  observer: "Live Observer",
  reviewer: "Code-Diff & Answer Reviewer",
  judge: "Evaluation Judge",
  synthesizer: "Synthesizer"
};

export const AgentStudioPanel: React.FC = () => {
  const [agents, setAgents] = useState<PlatformAgentConfig[]>([]);
  const [aiStatus, setAiStatus] = useState<OrganizerAiStatus | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Draft editor state for currently selected agent
  const [model, setModel] = useState("gemini-2.5-flash");
  const [enabled, setEnabled] = useState(true);
  const [weightInput, setWeightInput] = useState<string>("");
  const [systemInstructions, setSystemInstructions] = useState("");
  const [skillMarkdown, setSkillMarkdown] = useState("");

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((curr) => (curr === msg ? null : curr));
    }, 3500);
  };

  const hydrateDraft = (agent: PlatformAgentConfig) => {
    setModel(agent.model || "gemini-2.5-flash");
    setEnabled(agent.enabled);
    setWeightInput(
      agent.weight !== null && agent.weight !== undefined ? String(agent.weight) : ""
    );
    setSystemInstructions(agent.system_instructions ?? "");
    setSkillMarkdown(agent.skill_markdown ?? "");
  };

  const loadAgents = async (keepSelection = true) => {
    setLoading(true);
    setError(null);
    try {
      const [list, status] = await Promise.all([
        listPlatformAgents(),
        getOrganizerAiStatus().catch(() => null)
      ]);
      setAgents(list);
      setAiStatus(status);
      if (list.length > 0) {
        const orderedList = CATEGORY_ORDER.flatMap((group) =>
          list.filter((a) => a.category === group.id)
        );
        const firstOrdered = orderedList[0] ?? list[0];
        const nextSelected =
          keepSelection && selectedId
            ? list.find((a) => a.agent_id === selectedId) ?? firstOrdered
            : firstOrdered;
        setSelectedId(nextSelected.agent_id);
        hydrateDraft(nextSelected);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load platform agents.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAgents(false).catch(console.error);
  }, []);

  const selectedAgent = useMemo(
    () => agents.find((a) => a.agent_id === selectedId) ?? null,
    [agents, selectedId]
  );

  const handleSelectAgent = (agent: PlatformAgentConfig) => {
    setSelectedId(agent.agent_id);
    hydrateDraft(agent);
    setError(null);
  };

  const isJudge = selectedAgent
    ? selectedAgent.category === "judge" || selectedAgent.weight !== null
    : false;

  const isDirty = useMemo(() => {
    if (!selectedAgent) return false;
    const savedWeight =
      selectedAgent.weight !== null && selectedAgent.weight !== undefined
        ? String(selectedAgent.weight)
        : "";
    return (
      model !== (selectedAgent.model || "gemini-2.5-flash") ||
      enabled !== selectedAgent.enabled ||
      (isJudge && weightInput !== savedWeight) ||
      systemInstructions !== (selectedAgent.system_instructions ?? "") ||
      skillMarkdown !== (selectedAgent.skill_markdown ?? "")
    );
  }, [selectedAgent, model, enabled, isJudge, weightInput, systemInstructions, skillMarkdown]);

  const groupedAgents = useMemo(() => {
    return CATEGORY_ORDER.map((group) => ({
      ...group,
      items: agents.filter((a) => a.category === group.id)
    })).filter((g) => g.items.length > 0);
  }, [agents]);

  const judgeWeightSum = useMemo(() => {
    const judges = agents.filter((a) => a.category === "judge" && a.enabled);
    return judges.reduce((sum, j) => sum + (j.weight ?? 0), 0);
  }, [agents]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedAgent) return;
    setSaving(true);
    setError(null);

    try {
      let parsedWeight: number | null | undefined = undefined;
      if (isJudge) {
        if (weightInput.trim() === "") {
          parsedWeight = null;
        } else {
          const num = Number(weightInput);
          if (Number.isNaN(num) || num < 0 || num > 1) {
            throw new Error("Judge weight must be a number between 0 and 1 (e.g. 0.40).");
          }
          parsedWeight = num;
        }
      }

      const updated = await updatePlatformAgent(selectedAgent.agent_id, {
        model: model.trim() || "gemini-2.5-flash",
        enabled,
        ...(isJudge ? { weight: parsedWeight } : {}),
        system_instructions: systemInstructions,
        skill_markdown: skillMarkdown
      });

      setAgents((prev) =>
        prev.map((a) => (a.agent_id === updated.agent_id ? updated : a))
      );
      hydrateDraft(updated);
      showToast(`Saved "${updated.display_name}" configuration.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save agent configuration.");
    } finally {
      setSaving(false);
    }
  };

  const handleResetDefaults = async () => {
    setResetting(true);
    setError(null);
    try {
      const defaults = await resetPlatformAgents();
      setAgents(defaults);
      const nextSelected =
        defaults.find((a) => a.agent_id === selectedId) ?? defaults[0] ?? null;
      if (nextSelected) {
        setSelectedId(nextSelected.agent_id);
        hydrateDraft(nextSelected);
      }
      showToast("All platform agents reset to default configurations.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset agent defaults.");
    } finally {
      setResetting(false);
    }
  };

  if (loading && agents.length === 0) {
    return (
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-12 text-center space-y-3">
        <RefreshCw className="w-5 h-5 animate-spin text-slate-400 mx-auto" />
        <p className="text-xs font-medium text-slate-500">Loading platform agents...</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Live Gemini Runtime Readiness Banner */}
      {aiStatus && (
        <div
          className={`px-4 py-3 rounded-2xl border flex flex-wrap items-center justify-between gap-3 text-xs ${
            aiStatus.mode === "live"
              ? "bg-emerald-50/70 border-emerald-200 text-emerald-900"
              : "bg-amber-50/70 border-amber-200 text-amber-900"
          }`}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                aiStatus.mode === "live" ? "bg-emerald-500" : "bg-amber-500"
              }`}
            />
            <span className="font-semibold">
              {aiStatus.mode === "live"
                ? "Live Gemini AI Active"
                : aiStatus.mode === "partial"
                ? "Partial Live AI Mode"
                : "Offline Fallback Mode"}
            </span>
            <span className="text-[11px] opacity-80">
              {aiStatus.mode === "live"
                ? `Gemini Chat & Evaluation Agents connected (default: ${aiStatus.default_model}).`
                : "Set GEMINI_API_KEY in your server .env (or Cloud Run Secret Manager) and restart to enable live Gemini responses."}
            </span>
          </div>
          <div className="flex items-center gap-2 text-[11px] font-medium shrink-0">
            <span
              className={`px-2 py-0.5 rounded-full border ${
                aiStatus.live_gemini_chat
                  ? "bg-white/80 border-emerald-200 text-emerald-700"
                  : "bg-white/80 border-amber-200 text-amber-700"
              }`}
            >
              Chat: {aiStatus.live_gemini_chat ? "Live" : "Fallback"}
            </span>
            <span
              className={`px-2 py-0.5 rounded-full border ${
                aiStatus.live_adk_jury
                  ? "bg-white/80 border-emerald-200 text-emerald-700"
                  : "bg-white/80 border-amber-200 text-amber-700"
              }`}
            >
              Evaluation Jury: {aiStatus.live_adk_jury ? "Live" : "Fallback"}
            </span>
          </div>
        </div>
      )}

      {/* Top Action / Feedback Bar */}
      {toast && (
        <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs flex items-center justify-between gap-2 shadow-sm">
          <span className="flex items-center gap-2 font-medium">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            {toast}
          </span>
        </div>
      )}

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center justify-between gap-3">
          <span className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
            {error}
          </span>
          <button
            type="button"
            onClick={() => loadAgents(true)}
            className="px-2.5 py-1 rounded-lg bg-white border border-rose-200 text-rose-700 font-semibold hover:bg-rose-50 shrink-0"
          >
            Retry
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Master List */}
        <aside className="lg:col-span-4 bg-white border border-[#e4e7ec] rounded-2xl shadow-[0_1px_2px_rgba(16,24,40,0.04)] overflow-hidden">
          <div className="px-4 py-3.5 border-b border-[#f2f4f7] flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Bot className="w-4 h-4 text-indigo-600" />
              <span className="text-xs font-semibold text-slate-900">
                Platform Agents ({agents.length})
              </span>
            </div>
            <button
              type="button"
              onClick={handleResetDefaults}
              disabled={resetting || saving}
              title="Reset all agents to factory defaults"
              className="px-2.5 py-1 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-45 text-[11px] font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1 transition"
            >
              <RotateCcw className={`w-3 h-3 ${resetting ? "animate-spin" : ""}`} />
              {resetting ? "Resetting..." : "Reset Defaults"}
            </button>
          </div>

          <div className="divide-y divide-[#f2f4f7]">
            {groupedAgents.map((group) => (
              <div key={group.id} className="p-2.5 space-y-1">
                <div className="px-2.5 py-1 flex items-center justify-between">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    {group.label}
                  </span>
                  {group.id === "judge" && (
                    <span className="text-[10px] font-mono text-slate-400">
                      Sum: {Math.round(judgeWeightSum * 100)}%
                    </span>
                  )}
                </div>

                {group.items.map((agent) => {
                  const active = agent.agent_id === selectedId;
                  return (
                    <button
                      key={agent.agent_id}
                      type="button"
                      onClick={() => handleSelectAgent(agent)}
                      className={`w-full px-3 py-2.5 rounded-xl text-left transition flex items-start justify-between gap-2.5 ${
                        active
                          ? "bg-slate-900 text-white shadow-sm"
                          : "hover:bg-slate-50 text-slate-800"
                      }`}
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <span
                          className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${
                            agent.enabled
                              ? "bg-emerald-500"
                              : active
                              ? "bg-slate-500"
                              : "bg-slate-300"
                          }`}
                          title={agent.enabled ? "Enabled" : "Disabled"}
                        />
                        <div className="min-w-0">
                          <div className="text-xs font-semibold truncate">{agent.display_name}</div>
                          <div
                            className={`text-[10px] font-mono truncate mt-0.5 ${
                              active ? "text-slate-300" : "text-slate-400"
                            }`}
                          >
                            {agent.model}
                          </div>
                        </div>
                      </div>

                      {agent.weight !== null && agent.weight !== undefined && (
                        <span
                          className={`px-1.5 py-0.5 rounded-md font-mono text-[10px] font-semibold shrink-0 ${
                            active
                              ? "bg-white/15 text-white"
                              : "bg-indigo-50 text-indigo-700 border border-indigo-100"
                          }`}
                        >
                          {Math.round(agent.weight * 100)}%
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </aside>

        {/* Right Detail Editor */}
        <div className="lg:col-span-8">
          {selectedAgent ? (
            <form
              onSubmit={handleSave}
              className="bg-white border border-[#e4e7ec] rounded-2xl shadow-[0_1px_2px_rgba(16,24,40,0.04)] overflow-hidden"
            >
              {/* Editor Header */}
              <div className="p-6 border-b border-[#f2f4f7] flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-semibold text-slate-900">
                      {selectedAgent.display_name}
                    </h2>
                    <span className="px-2 py-0.5 rounded-full bg-indigo-50 border border-indigo-100 text-indigo-700 text-[10px] font-semibold">
                      {CATEGORY_LABEL_MAP[selectedAgent.category]}
                    </span>
                    <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 font-mono text-[10px]">
                      {selectedAgent.agent_id}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 leading-relaxed">
                    {selectedAgent.description}
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {isDirty && (
                    <span className="px-2.5 py-1 rounded-full bg-amber-50 border border-amber-200 text-amber-700 text-[11px] font-medium">
                      Unsaved changes
                    </span>
                  )}
                  <button
                    type="submit"
                    disabled={saving || resetting}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
                  >
                    <Save className="w-3.5 h-3.5" />
                    {saving ? "Saving..." : "Save Changes"}
                  </button>
                </div>
              </div>

              {/* Editor Body */}
              <div className="p-6 space-y-5">
                {/* Model, Enabled Toggle, and Judge Weight */}
                <div
                  className={`grid grid-cols-1 ${
                    isJudge ? "md:grid-cols-12" : "md:grid-cols-12"
                  } gap-4 items-start`}
                >
                  <div className={isJudge ? "md:col-span-6" : "md:col-span-8"}>
                    <label className="block text-xs font-medium text-slate-700 mb-1.5">
                      Model
                    </label>
                    <input
                      type="text"
                      list="agent-studio-model-suggestions"
                      value={model}
                      onChange={(e) => setModel(e.target.value)}
                      placeholder="e.g. gemini-2.5-flash"
                      className="saas-input w-full px-3.5 py-2 rounded-xl text-xs font-mono"
                    />
                    <datalist id="agent-studio-model-suggestions">
                      {MODEL_SUGGESTIONS.map((m) => (
                        <option key={m} value={m} />
                      ))}
                    </datalist>
                    <p className="text-[11px] text-slate-400 mt-1">
                      Select a suggested model or type any custom model identifier.
                    </p>
                  </div>

                  {isJudge && (
                    <div className="md:col-span-3">
                      <label className="block text-xs font-medium text-slate-700 mb-1.5">
                        Weight (0–1)
                      </label>
                      <div className="relative">
                        <input
                          type="number"
                          min={0}
                          max={1}
                          step={0.05}
                          value={weightInput}
                          onChange={(e) => setWeightInput(e.target.value)}
                          placeholder="0.33"
                          className="saas-input w-full pl-3.5 pr-12 py-2 rounded-xl text-xs font-mono"
                        />
                        {weightInput !== "" && !Number.isNaN(Number(weightInput)) && (
                          <span className="absolute right-3 top-1/2 -translate-y-1/2 text-[10px] font-mono text-slate-400">
                            {Math.round(Number(weightInput) * 100)}%
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">Scoring contribution</p>
                    </div>
                  )}

                  <div className={isJudge ? "md:col-span-3" : "md:col-span-4"}>
                    <label className="block text-xs font-medium text-slate-700 mb-1.5">
                      Status
                    </label>
                    <div className="h-[36px] px-3 rounded-xl bg-slate-50 border border-[#e4e7ec] flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-slate-700">
                        {enabled ? "Enabled" : "Disabled"}
                      </span>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={enabled}
                        onClick={() => setEnabled((v) => !v)}
                        className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus:ring-2 focus:ring-indigo-500/30 ${
                          enabled ? "bg-emerald-600" : "bg-slate-300"
                        }`}
                      >
                        <span
                          className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                            enabled ? "translate-x-4" : "translate-x-0"
                          }`}
                        />
                      </button>
                    </div>
                  </div>
                </div>

                {/* System Instructions */}
                <div>
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <label className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
                      System Instructions
                    </label>
                    <span className="text-[11px] font-mono text-slate-400">
                      {systemInstructions.length} chars
                    </span>
                  </div>
                  <textarea
                    rows={7}
                    value={systemInstructions}
                    onChange={(e) => setSystemInstructions(e.target.value)}
                    placeholder="Define the agent's primary role, evaluation rubric, and output requirements..."
                    className="saas-input w-full px-4 py-3 rounded-xl text-xs leading-relaxed text-slate-800"
                  />
                </div>

                {/* Skill File (SKILL.md) */}
                <div>
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <label className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                      <FileCode2 className="w-3.5 h-3.5 text-indigo-600" />
                      Skill File
                      <span className="px-1.5 py-0.5 rounded bg-slate-100 border border-[#e4e7ec] font-mono text-[10px] font-medium text-slate-600">
                        SKILL.md
                      </span>
                    </label>
                    <span className="text-[11px] font-mono text-slate-400">
                      {skillMarkdown.length} chars
                    </span>
                  </div>
                  <textarea
                    rows={9}
                    value={skillMarkdown}
                    onChange={(e) => setSkillMarkdown(e.target.value)}
                    placeholder={`# Agent Skill File\n\n## Evaluation Checklist\n- Cite concrete file diffs, terminal runs, and test evidence\n- Prioritize root-cause accuracy and clean design`}
                    className="saas-input w-full px-4 py-3 rounded-xl text-xs font-mono leading-relaxed text-slate-800"
                  />
                  <p className="text-[11px] text-slate-400 mt-1">
                    Markdown skill context injected alongside system instructions when this agent
                    runs.
                  </p>
                </div>
              </div>

              {/* Footer Actions */}
              <div className="px-6 py-4 bg-slate-50/70 border-t border-[#f2f4f7] flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={!isDirty || saving}
                    onClick={() => hydrateDraft(selectedAgent)}
                    className="px-3 py-1.5 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-40 text-xs font-medium text-slate-700 transition"
                  >
                    Discard Changes
                  </button>
                  <button
                    type="button"
                    disabled={resetting || saving}
                    onClick={handleResetDefaults}
                    className="px-3 py-1.5 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-40 text-xs font-medium text-slate-600 inline-flex items-center gap-1.5 transition"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    Reset Defaults
                  </button>
                </div>

                <button
                  type="submit"
                  disabled={saving || resetting}
                  className="px-5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
                >
                  <Save className="w-3.5 h-3.5" />
                  {saving ? "Saving..." : "Save Changes"}
                </button>
              </div>
            </form>
          ) : (
            <div className="bg-white border border-[#e4e7ec] rounded-2xl p-12 text-center text-xs text-slate-400">
              Select an agent from the list to view or edit its configuration.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
