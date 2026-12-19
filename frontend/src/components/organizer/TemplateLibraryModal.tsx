import React, { useMemo, useState } from "react";
import { BookOpen, Check, FileCode2, Layers, Search, Sparkles, X } from "lucide-react";
import {
  ASSISTANT_BUNDLE_PRESETS,
  ASSISTANT_SKILL_TEMPLATES,
  SYSTEM_INSTRUCTION_TEMPLATES
} from "../../data/assistantTemplates";

export type TemplateLibraryTab = "bundles" | "instructions" | "skills";

interface Props {
  open: boolean;
  initialTab?: TemplateLibraryTab;
  onClose: () => void;
  onApplyInstructions: (content: string, templateName: string) => void;
  onApplySkillMd: (content: string, templateName: string) => void;
  onApplyBundle: (instructions: string, skillMd: string, bundleName: string) => void;
}

export const TemplateLibraryModal: React.FC<Props> = ({
  open,
  initialTab = "bundles",
  onClose,
  onApplyInstructions,
  onApplySkillMd,
  onApplyBundle
}) => {
  const [tab, setTab] = useState<TemplateLibraryTab>(initialTab);
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string>("");

  React.useEffect(() => {
    if (open) {
      setTab(initialTab);
      setSearch("");
      if (initialTab === "bundles") {
        setSelectedId(ASSISTANT_BUNDLE_PRESETS[0]?.id ?? "");
      } else if (initialTab === "instructions") {
        setSelectedId(SYSTEM_INSTRUCTION_TEMPLATES[0]?.id ?? "");
      } else {
        setSelectedId(ASSISTANT_SKILL_TEMPLATES[0]?.id ?? "");
      }
    }
  }, [open, initialTab]);

  const query = search.trim().toLowerCase();

  const filteredBundles = useMemo(
    () =>
      ASSISTANT_BUNDLE_PRESETS.filter(
        (b) =>
          !query ||
          b.name.toLowerCase().includes(query) ||
          b.summary.toLowerCase().includes(query) ||
          b.badge.toLowerCase().includes(query)
      ),
    [query]
  );

  const filteredInstructions = useMemo(
    () =>
      SYSTEM_INSTRUCTION_TEMPLATES.filter(
        (t) =>
          !query ||
          t.name.toLowerCase().includes(query) ||
          t.category.toLowerCase().includes(query) ||
          t.summary.toLowerCase().includes(query)
      ),
    [query]
  );

  const filteredSkills = useMemo(
    () =>
      ASSISTANT_SKILL_TEMPLATES.filter(
        (t) =>
          !query ||
          t.name.toLowerCase().includes(query) ||
          t.category.toLowerCase().includes(query) ||
          t.summary.toLowerCase().includes(query)
      ),
    [query]
  );

  if (!open) return null;

  const activeBundle =
    filteredBundles.find((b) => b.id === selectedId) ?? filteredBundles[0] ?? null;
  const activeInstruction =
    filteredInstructions.find((t) => t.id === selectedId) ?? filteredInstructions[0] ?? null;
  const activeSkill =
    filteredSkills.find((t) => t.id === selectedId) ?? filteredSkills[0] ?? null;

  const bundleInst = activeBundle
    ? SYSTEM_INSTRUCTION_TEMPLATES.find((i) => i.id === activeBundle.instructionId)
    : null;
  const bundleSkill = activeBundle
    ? ASSISTANT_SKILL_TEMPLATES.find((s) => s.id === activeBundle.skillId)
    : null;

  const handleTabSwitch = (nextTab: TemplateLibraryTab) => {
    setTab(nextTab);
    if (nextTab === "bundles") setSelectedId(ASSISTANT_BUNDLE_PRESETS[0]?.id ?? "");
    if (nextTab === "instructions") setSelectedId(SYSTEM_INSTRUCTION_TEMPLATES[0]?.id ?? "");
    if (nextTab === "skills") setSelectedId(ASSISTANT_SKILL_TEMPLATES[0]?.id ?? "");
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-white border border-[#e4e7ec] rounded-2xl shadow-2xl w-full max-w-4xl h-[580px] max-h-[88vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-[#e4e7ec] flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center">
              <BookOpen className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Assistant Instruction &amp; Skill Library
              </h3>
              <p className="text-[11px] text-slate-500">
                Choose a curated template and customize it for your assessment.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Tabs + Search */}
        <div className="px-6 py-3 bg-[#fafbfc] border-b border-[#e4e7ec] flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div className="inline-flex items-center p-1 rounded-xl bg-slate-100 border border-slate-200/80 text-xs font-medium">
            <button
              type="button"
              onClick={() => handleTabSwitch("bundles")}
              className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                tab === "bundles"
                  ? "bg-white text-slate-900 shadow-sm font-semibold"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Layers className="w-3.5 h-3.5 text-indigo-600" />
              Full Presets ({ASSISTANT_BUNDLE_PRESETS.length})
            </button>
            <button
              type="button"
              onClick={() => handleTabSwitch("instructions")}
              className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                tab === "instructions"
                  ? "bg-white text-slate-900 shadow-sm font-semibold"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
              System Instructions ({SYSTEM_INSTRUCTION_TEMPLATES.length})
            </button>
            <button
              type="button"
              onClick={() => handleTabSwitch("skills")}
              className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                tab === "skills"
                  ? "bg-white text-slate-900 shadow-sm font-semibold"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <FileCode2 className="w-3.5 h-3.5 text-indigo-600" />
              Skill Files ({ASSISTANT_SKILL_TEMPLATES.length})
            </button>
          </div>

          <div className="relative w-60 max-w-full">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter templates..."
              className="w-full pl-8 pr-3 py-1.5 text-xs bg-white border border-[#d0d5dd] rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
            />
          </div>
        </div>

        {/* Split List + Preview */}
        <div className="flex-1 min-h-0 grid grid-cols-1 md:grid-cols-12">
          {/* Left Template List */}
          <div className="md:col-span-5 border-r border-[#e4e7ec] overflow-y-auto p-3 space-y-1.5 bg-white">
            {tab === "bundles" &&
              filteredBundles.map((b) => {
                const isSelected = activeBundle?.id === b.id;
                return (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => setSelectedId(b.id)}
                    className={`w-full text-left p-3 rounded-xl border transition ${
                      isSelected
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                        : "border-transparent hover:bg-slate-50 hover:border-[#e4e7ec] text-slate-800"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold">{b.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                          isSelected
                            ? "bg-white/15 text-indigo-200"
                            : "bg-indigo-50 text-indigo-700"
                        }`}
                      >
                        {b.badge}
                      </span>
                    </div>
                    <p
                      className={`text-[11px] mt-1 leading-relaxed ${
                        isSelected ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {b.summary}
                    </p>
                  </button>
                );
              })}

            {tab === "instructions" &&
              filteredInstructions.map((t) => {
                const isSelected = activeInstruction?.id === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSelectedId(t.id)}
                    className={`w-full text-left p-3 rounded-xl border transition ${
                      isSelected
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                        : "border-transparent hover:bg-slate-50 hover:border-[#e4e7ec] text-slate-800"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold">{t.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                          isSelected
                            ? "bg-white/15 text-indigo-200"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {t.badge}
                      </span>
                    </div>
                    <p
                      className={`text-[11px] mt-1 leading-relaxed ${
                        isSelected ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {t.summary}
                    </p>
                  </button>
                );
              })}

            {tab === "skills" &&
              filteredSkills.map((t) => {
                const isSelected = activeSkill?.id === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSelectedId(t.id)}
                    className={`w-full text-left p-3 rounded-xl border transition ${
                      isSelected
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                        : "border-transparent hover:bg-slate-50 hover:border-[#e4e7ec] text-slate-800"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold">{t.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                          isSelected
                            ? "bg-white/15 text-indigo-200"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {t.badge}
                      </span>
                    </div>
                    <p
                      className={`text-[11px] mt-1 leading-relaxed ${
                        isSelected ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {t.summary}
                    </p>
                  </button>
                );
              })}
          </div>

          {/* Right Preview Pane */}
          <div className="md:col-span-7 overflow-y-auto p-5 bg-[#fafbfc] flex flex-col justify-between gap-4">
            {tab === "bundles" && activeBundle && bundleInst && bundleSkill && (
              <>
                <div className="space-y-4">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                      Full Preset (Instructions + SKILL.md)
                    </div>
                    <h4 className="text-sm font-semibold text-slate-900 mt-0.5">
                      {activeBundle.name}
                    </h4>
                    <p className="text-xs text-slate-600 mt-1">{activeBundle.summary}</p>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold text-slate-700 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
                      System Instructions
                    </div>
                    <div className="p-3 rounded-xl bg-white border border-[#e4e7ec] text-xs text-slate-700 leading-relaxed whitespace-pre-wrap">
                      {bundleInst.content}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold text-slate-700 flex items-center gap-1.5">
                      <FileCode2 className="w-3.5 h-3.5 text-indigo-600" />
                      Assistant Skill File (SKILL.md)
                    </div>
                    <pre className="p-3 rounded-xl bg-white border border-[#e4e7ec] text-[11px] font-mono text-slate-700 leading-relaxed whitespace-pre-wrap overflow-x-auto">
                      {bundleSkill.content}
                    </pre>
                  </div>
                </div>

                <div className="pt-3 border-t border-[#e4e7ec] flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onApplyBundle(bundleInst.content, bundleSkill.content, activeBundle.name);
                      onClose();
                    }}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-sm"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Apply Both Templates
                  </button>
                </div>
              </>
            )}

            {tab === "instructions" && activeInstruction && (
              <>
                <div className="space-y-3">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                      {activeInstruction.category} · System Instructions
                    </div>
                    <h4 className="text-sm font-semibold text-slate-900 mt-0.5">
                      {activeInstruction.name}
                    </h4>
                    <p className="text-xs text-slate-600 mt-1">{activeInstruction.summary}</p>
                  </div>
                  <div className="p-4 rounded-xl bg-white border border-[#e4e7ec] text-xs text-slate-800 leading-relaxed whitespace-pre-wrap">
                    {activeInstruction.content}
                  </div>
                </div>

                <div className="pt-3 border-t border-[#e4e7ec] flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onApplyInstructions(activeInstruction.content, activeInstruction.name);
                      onClose();
                    }}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-sm"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Use System Instructions
                  </button>
                </div>
              </>
            )}

            {tab === "skills" && activeSkill && (
              <>
                <div className="space-y-3">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                      {activeSkill.category} · SKILL.md
                    </div>
                    <h4 className="text-sm font-semibold text-slate-900 mt-0.5">
                      {activeSkill.name}
                    </h4>
                    <p className="text-xs text-slate-600 mt-1">{activeSkill.summary}</p>
                  </div>
                  <pre className="p-4 rounded-xl bg-white border border-[#e4e7ec] text-[11.5px] font-mono text-slate-800 leading-relaxed whitespace-pre-wrap overflow-x-auto">
                    {activeSkill.content}
                  </pre>
                </div>

                <div className="pt-3 border-t border-[#e4e7ec] flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onApplySkillMd(activeSkill.content, activeSkill.name);
                      onClose();
                    }}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-sm"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Use Skill Template
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
