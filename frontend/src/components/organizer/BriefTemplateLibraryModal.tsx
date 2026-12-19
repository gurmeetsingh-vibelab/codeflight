import React, { useEffect, useMemo, useState } from "react";
import { BookOpen, Check, ClipboardCheck, FileText, Layers, Search, X } from "lucide-react";
import {
  ASSESSMENT_GUIDELINE_TEMPLATES,
  BRIEF_BUNDLE_PRESETS,
  BriefTrackCategory,
  PROBLEM_STATEMENT_TEMPLATES
} from "../../data/briefTemplates";
import { MarkdownMessage } from "../ide/MarkdownMessage";

export type BriefLibraryTab = "bundles" | "problems" | "guidelines";

interface Props {
  open: boolean;
  initialTab?: BriefLibraryTab;
  onClose: () => void;
  onApplyProblem: (content: string, templateName: string) => void;
  onApplyGuidelines: (content: string, templateName: string) => void;
  onApplyBundle: (problemMd: string, guidelinesMd: string, bundleName: string) => void;
}

const TRACK_FILTERS: Array<"All" | BriefTrackCategory> = [
  "All",
  "SDE",
  "Systems",
  "AppSec",
  "DevOps / SRE",
  "QA / SDET",
  "MLOps / Data",
  "Greenfield"
];

export const BriefTemplateLibraryModal: React.FC<Props> = ({
  open,
  initialTab = "problems",
  onClose,
  onApplyProblem,
  onApplyGuidelines,
  onApplyBundle
}) => {
  const [tab, setTab] = useState<BriefLibraryTab>(initialTab);
  const [search, setSearch] = useState("");
  const [trackFilter, setTrackFilter] = useState<"All" | BriefTrackCategory>("All");
  const [selectedId, setSelectedId] = useState<string>("");

  useEffect(() => {
    if (!open) return;
    setTab(initialTab);
    setSearch("");
    setTrackFilter("All");
    if (initialTab === "bundles") setSelectedId(BRIEF_BUNDLE_PRESETS[0]?.id ?? "");
    if (initialTab === "problems") setSelectedId(PROBLEM_STATEMENT_TEMPLATES[0]?.id ?? "");
    if (initialTab === "guidelines") setSelectedId(ASSESSMENT_GUIDELINE_TEMPLATES[0]?.id ?? "");
  }, [open, initialTab]);

  const query = search.trim().toLowerCase();

  const filteredBundles = useMemo(
    () =>
      BRIEF_BUNDLE_PRESETS.filter(
        (b) =>
          (trackFilter === "All" || b.track === trackFilter) &&
          (!query ||
            b.name.toLowerCase().includes(query) ||
            b.summary.toLowerCase().includes(query) ||
            b.track.toLowerCase().includes(query))
      ),
    [query, trackFilter]
  );

  const filteredProblems = useMemo(
    () =>
      PROBLEM_STATEMENT_TEMPLATES.filter(
        (p) =>
          (trackFilter === "All" || p.track === trackFilter) &&
          (!query ||
            p.name.toLowerCase().includes(query) ||
            p.summary.toLowerCase().includes(query) ||
            p.languageHint.toLowerCase().includes(query) ||
            p.track.toLowerCase().includes(query))
      ),
    [query, trackFilter]
  );

  const filteredGuidelines = useMemo(
    () =>
      ASSESSMENT_GUIDELINE_TEMPLATES.filter(
        (g) =>
          !query ||
          g.name.toLowerCase().includes(query) ||
          g.summary.toLowerCase().includes(query) ||
          g.audience.toLowerCase().includes(query)
      ),
    [query]
  );

  if (!open) return null;

  const activeBundle =
    filteredBundles.find((b) => b.id === selectedId) ?? filteredBundles[0] ?? null;
  const activeProblem =
    filteredProblems.find((p) => p.id === selectedId) ?? filteredProblems[0] ?? null;
  const activeGuideline =
    filteredGuidelines.find((g) => g.id === selectedId) ?? filteredGuidelines[0] ?? null;

  const bundleProblem = activeBundle
    ? PROBLEM_STATEMENT_TEMPLATES.find((p) => p.id === activeBundle.problemId)
    : null;
  const bundleGuideline = activeBundle
    ? ASSESSMENT_GUIDELINE_TEMPLATES.find((g) => g.id === activeBundle.guidelineId)
    : null;

  const switchTab = (next: BriefLibraryTab) => {
    setTab(next);
    setTrackFilter("All");
    if (next === "bundles") setSelectedId(BRIEF_BUNDLE_PRESETS[0]?.id ?? "");
    if (next === "problems") setSelectedId(PROBLEM_STATEMENT_TEMPLATES[0]?.id ?? "");
    if (next === "guidelines") setSelectedId(ASSESSMENT_GUIDELINE_TEMPLATES[0]?.id ?? "");
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/35 backdrop-blur-[3px] flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-white border border-slate-200/90 rounded-2xl shadow-2xl w-full max-w-5xl h-[650px] max-h-[90vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200/75 flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center">
              <BookOpen className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Problem Statement &amp; Assessment Guidelines Library
              </h3>
              <p className="text-xs text-slate-500">
                Browse production-grade candidate briefs and handbooks, then tailor them to your
                assessment.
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

        {/* Tabs + Search + Track Chips */}
        <div className="px-6 py-3 bg-[#f9fafb] border-b border-slate-200/75 space-y-2.5 shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex items-center p-1 rounded-xl bg-slate-100 border border-slate-200/70 text-xs font-medium">
              <button
                type="button"
                onClick={() => switchTab("problems")}
                className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                  tab === "problems"
                    ? "bg-white text-slate-900 shadow-xs font-semibold"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <FileText className="w-3.5 h-3.5 text-indigo-600" />
                Problem Statements ({PROBLEM_STATEMENT_TEMPLATES.length})
              </button>
              <button
                type="button"
                onClick={() => switchTab("guidelines")}
                className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                  tab === "guidelines"
                    ? "bg-white text-slate-900 shadow-xs font-semibold"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <ClipboardCheck className="w-3.5 h-3.5 text-indigo-600" />
                Assessment Guidelines ({ASSESSMENT_GUIDELINE_TEMPLATES.length})
              </button>
              <button
                type="button"
                onClick={() => switchTab("bundles")}
                className={`px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition ${
                  tab === "bundles"
                    ? "bg-white text-slate-900 shadow-xs font-semibold"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Layers className="w-3.5 h-3.5 text-indigo-600" />
                Complete Brief Packs ({BRIEF_BUNDLE_PRESETS.length})
              </button>
            </div>

            <div className="relative w-64 max-w-full">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by track, topic, or language..."
                className="saas-input w-full pl-8 pr-3 py-1.5 text-xs"
              />
            </div>
          </div>

          {tab !== "guidelines" && (
            <div className="flex flex-wrap items-center gap-1.5">
              {TRACK_FILTERS.map((trk) => {
                const active = trackFilter === trk;
                return (
                  <button
                    key={trk}
                    type="button"
                    onClick={() => setTrackFilter(trk)}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition ${
                      active
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-white text-slate-600 border-slate-200/80 hover:border-slate-300 hover:text-slate-900"
                    }`}
                  >
                    {trk}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Split List + Rich Markdown Preview */}
        <div className="flex-1 min-h-0 grid grid-cols-1 md:grid-cols-12">
          {/* Left Master List */}
          <div className="md:col-span-5 border-r border-slate-200/75 overflow-y-auto p-3 space-y-2 bg-white">
            {tab === "problems" &&
              filteredProblems.map((item) => {
                const selected = activeProblem?.id === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full text-left p-3.5 rounded-xl border transition ${
                      selected
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                        : "border-slate-200/70 bg-white hover:bg-slate-50 hover:border-slate-300 text-slate-800"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-xs font-semibold leading-snug">{item.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                          selected
                            ? "bg-white/15 text-indigo-200"
                            : "bg-indigo-50 text-indigo-700"
                        }`}
                      >
                        {item.track}
                      </span>
                    </div>
                    <p
                      className={`text-[11px] mt-1.5 leading-relaxed ${
                        selected ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {item.summary}
                    </p>
                    <div
                      className={`mt-2 flex items-center gap-2 text-[10px] font-medium ${
                        selected ? "text-slate-300" : "text-slate-400"
                      }`}
                    >
                      <span>{item.difficulty}</span>
                      <span>·</span>
                      <span className="truncate">{item.languageHint}</span>
                    </div>
                  </button>
                );
              })}

            {tab === "guidelines" &&
              filteredGuidelines.map((item) => {
                const selected = activeGuideline?.id === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full text-left p-3.5 rounded-xl border transition ${
                      selected
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                        : "border-slate-200/70 bg-white hover:bg-slate-50 hover:border-slate-300 text-slate-800"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-xs font-semibold leading-snug">{item.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                          selected
                            ? "bg-white/15 text-indigo-200"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {item.badge}
                      </span>
                    </div>
                    <p
                      className={`text-[11px] mt-1.5 leading-relaxed ${
                        selected ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {item.summary}
                    </p>
                  </button>
                );
              })}

            {tab === "bundles" &&
              filteredBundles.map((item) => {
                const selected = activeBundle?.id === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full text-left p-3.5 rounded-xl border transition ${
                      selected
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                        : "border-slate-200/70 bg-white hover:bg-slate-50 hover:border-slate-300 text-slate-800"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-xs font-semibold leading-snug">{item.name}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                          selected
                            ? "bg-white/15 text-indigo-200"
                            : "bg-indigo-50 text-indigo-700"
                        }`}
                      >
                        {item.badge}
                      </span>
                    </div>
                    <p
                      className={`text-[11px] mt-1.5 leading-relaxed ${
                        selected ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {item.summary}
                    </p>
                  </button>
                );
              })}
          </div>

          {/* Right Rendered Preview */}
          <div className="md:col-span-7 overflow-y-auto p-5 bg-[#f9fafb] flex flex-col justify-between gap-4">
            {tab === "problems" && activeProblem && (
              <>
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2 text-[11px] font-medium text-indigo-600">
                    <span className="px-2 py-0.5 rounded-full bg-indigo-50 border border-indigo-100">
                      {activeProblem.track}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200/80 text-slate-600">
                      {activeProblem.difficulty}
                    </span>
                    <span className="text-slate-500">{activeProblem.languageHint}</span>
                  </div>
                  <h4 className="text-base font-semibold text-slate-900">{activeProblem.name}</h4>
                  <div className="p-4 rounded-xl bg-white border border-slate-200/80 text-[13px] text-slate-800 leading-relaxed">
                    <MarkdownMessage content={activeProblem.content} />
                  </div>
                </div>

                <div className="pt-3 border-t border-slate-200/75 flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onApplyProblem(activeProblem.content, activeProblem.name);
                      onClose();
                    }}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-sm"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Use Problem Statement
                  </button>
                </div>
              </>
            )}

            {tab === "guidelines" && activeGuideline && (
              <>
                <div className="space-y-3">
                  <div className="flex items-center gap-2 text-[11px] font-medium">
                    <span className="px-2 py-0.5 rounded-full bg-indigo-50 border border-indigo-100 text-indigo-700">
                      {activeGuideline.audience}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200/80 text-slate-600">
                      {activeGuideline.badge}
                    </span>
                  </div>
                  <h4 className="text-base font-semibold text-slate-900">{activeGuideline.name}</h4>
                  <div className="p-4 rounded-xl bg-white border border-slate-200/80 text-[13px] text-slate-800 leading-relaxed">
                    <MarkdownMessage content={activeGuideline.content} />
                  </div>
                </div>

                <div className="pt-3 border-t border-slate-200/75 flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onApplyGuidelines(activeGuideline.content, activeGuideline.name);
                      onClose();
                    }}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-sm"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Use Assessment Guidelines
                  </button>
                </div>
              </>
            )}

            {tab === "bundles" && activeBundle && bundleProblem && bundleGuideline && (
              <>
                <div className="space-y-4">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                      {activeBundle.track} · Complete Candidate Brief Pack
                    </div>
                    <h4 className="text-base font-semibold text-slate-900 mt-0.5">
                      {activeBundle.name}
                    </h4>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
                      <FileText className="w-3.5 h-3.5 text-indigo-600" />
                      Problem Statement — {bundleProblem.name}
                    </div>
                    <div className="p-3.5 rounded-xl bg-white border border-slate-200/80 text-xs text-slate-700 max-h-52 overflow-y-auto">
                      <MarkdownMessage content={bundleProblem.content} />
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
                      <ClipboardCheck className="w-3.5 h-3.5 text-indigo-600" />
                      Assessment Guidelines — {bundleGuideline.name}
                    </div>
                    <div className="p-3.5 rounded-xl bg-white border border-slate-200/80 text-xs text-slate-700 max-h-44 overflow-y-auto">
                      <MarkdownMessage content={bundleGuideline.content} />
                    </div>
                  </div>
                </div>

                <div className="pt-3 border-t border-slate-200/75 flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onApplyBundle(
                        bundleProblem.content,
                        bundleGuideline.content,
                        activeBundle.name
                      );
                      onClose();
                    }}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-sm"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Apply Problem &amp; Guidelines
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
