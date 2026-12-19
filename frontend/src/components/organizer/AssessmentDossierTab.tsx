import React, { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Award,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Compass,
  ExternalLink,
  FileCode2,
  FileDiff,
  FileMinus2,
  FilePlus2,
  FileText,
  GitCompare,
  KeyRound,
  Lock,
  Pencil,
  Save,
  ShieldAlert,
  Sparkles,
  Terminal
} from "lucide-react";
import {
  AssessmentDossier,
  FileChangeSummary,
  ProficiencyRubricLevel,
  updateAssessmentPolicy
} from "../../api/organizerApi";
import { GroundTruthIncident, IncidentTicket } from "../../types/schemas";
import { MarkdownMessage } from "../ide/MarkdownMessage";
import { BriefTemplateLibraryModal } from "./BriefTemplateLibraryModal";
import { DiffViewerPanel, isEphemeralDiffPath, parseUnifiedDiff } from "./DiffViewerPanel";

export type GuideSubTab = "brief" | "guide" | "solution" | "files";

interface Props {
  assessmentId: string;
  dossier: AssessmentDossier | null;
  problemStatementMd: string;
  incidentDiff: string;
  filesChanged: string[];
  incidentTicket: IncidentTicket | null;
  groundTruth: GroundTruthIncident | null;
  requestedSubTab?: { tab: GuideSubTab; nonce: number } | null;
  onOpenFile: (path: string) => void;
  onOpenDiff: () => void;
  onProblemStatementSaved: (nextMd: string) => void;
  onAskAgentToBuildScenario: () => void;
}

const SUB_TABS: Array<{ id: GuideSubTab; label: string }> = [
  { id: "brief", label: "Problem Brief" },
  { id: "guide", label: "Guide & Rubric" },
  { id: "solution", label: "Solution Key" },
  { id: "files", label: "Files & Diff" }
];

function rubricAccent(level: string, index: number): {
  badge: string;
  dot: string;
  border: string;
} {
  const low = level.toLowerCase();
  if (low.includes("strong") || low.includes("senior") || index === 2) {
    return {
      badge: "bg-emerald-50 text-emerald-700 border-emerald-200/80",
      dot: "bg-emerald-500",
      border: "border-emerald-200/60"
    };
  }
  if (low.includes("proficient") || low.includes("solid") || index === 1) {
    return {
      badge: "bg-indigo-50 text-indigo-700 border-indigo-200/80",
      dot: "bg-indigo-500",
      border: "border-indigo-200/60"
    };
  }
  return {
    badge: "bg-amber-50 text-amber-700 border-amber-200/80",
    dot: "bg-amber-500",
    border: "border-[#e4e7ec]"
  };
}

function renderProseParagraphs(text: string): React.ReactNode {
  const trimmed = text.trim();
  if (!trimmed) return null;
  // If the text contains markdown headings, lists, bold, or code blocks, render via MarkdownMessage
  if (/(^#{1,4}\s|^\s*[-*•]\s|^\s*\d+\.\s|\*\*|```)/m.test(trimmed)) {
    return (
      <div className="text-[13px] text-slate-700 leading-relaxed">
        <MarkdownMessage content={trimmed} />
      </div>
    );
  }
  const paragraphs = trimmed.split(/\n{2,}/).filter((p) => p.trim().length > 0);
  return (
    <div className="space-y-2.5">
      {paragraphs.map((para, idx) => (
        <p key={idx} className="text-[13px] text-slate-700 leading-relaxed whitespace-pre-line">
          {para.trim()}
        </p>
      ))}
    </div>
  );
}

const SectionHeading: React.FC<{
  indexLabel?: string;
  title: string;
  subtitle?: string;
  rightSlot?: React.ReactNode;
}> = ({ indexLabel, title, subtitle, rightSlot }) => (
  <div className="flex items-start justify-between gap-3">
    <div className="space-y-0.5 min-w-0">
      <div className="flex items-center gap-2">
        {indexLabel && (
          <span className="font-mono text-[10px] font-semibold tracking-wider text-indigo-600 bg-indigo-50 px-1.5 py-0.5 rounded">
            {indexLabel}
          </span>
        )}
        <h3 className="text-[13px] font-semibold text-slate-900 tracking-tight">{title}</h3>
      </div>
      {subtitle && <p className="text-[11px] text-slate-500 leading-snug">{subtitle}</p>}
    </div>
    {rightSlot && <div className="shrink-0">{rightSlot}</div>}
  </div>
);

export const AssessmentDossierTab: React.FC<Props> = ({
  assessmentId,
  dossier,
  problemStatementMd,
  incidentDiff,
  filesChanged,
  incidentTicket,
  groundTruth,
  requestedSubTab,
  onOpenFile,
  onOpenDiff,
  onProblemStatementSaved,
  onAskAgentToBuildScenario
}) => {
  const [subTab, setSubTab] = useState<GuideSubTab>("brief");
  const [editingProblem, setEditingProblem] = useState(false);
  const [problemDraft, setProblemDraft] = useState(
    problemStatementMd || dossier?.candidate_problem_statement_md || ""
  );
  const [savingProblem, setSavingProblem] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [briefLibraryOpen, setBriefLibraryOpen] = useState(false);
  const [inlineDiffExpanded, setInlineDiffExpanded] = useState(true);

  const effectiveProblemMd = useMemo(() => {
    if (problemStatementMd && problemStatementMd.trim()) return problemStatementMd;
    if (dossier?.candidate_problem_statement_md && dossier.candidate_problem_statement_md.trim()) {
      return dossier.candidate_problem_statement_md;
    }
    return "";
  }, [problemStatementMd, dossier]);

  useEffect(() => {
    setProblemDraft(effectiveProblemMd);
  }, [effectiveProblemMd]);

  useEffect(() => {
    if (requestedSubTab) {
      setSubTab(requestedSubTab.tab);
    }
  }, [requestedSubTab]);

  const parsedDiffFiles = useMemo(() => parseUnifiedDiff(incidentDiff), [incidentDiff]);

  const mergedFileSummaries = useMemo<FileChangeSummary[]>(() => {
    const byPath = new Map<string, FileChangeSummary>();

    // Seed from dossier summaries first (preserves plain-English purpose_summary)
    for (const item of dossier?.modified_files_summary ?? []) {
      const norm = item.path.replace(/\\/g, "/").replace(/^\/+/, "");
      if (!norm || isEphemeralDiffPath(norm)) continue;
      byPath.set(norm, { ...item, path: norm });
    }

    // Merge real diff counts
    for (const diffFile of parsedDiffFiles) {
      const existing = byPath.get(diffFile.filePath);
      if (existing) {
        byPath.set(diffFile.filePath, {
          ...existing,
          change_type: existing.change_type || diffFile.changeType,
          lines_added: diffFile.addedCount || existing.lines_added,
          lines_removed: diffFile.removedCount || existing.lines_removed
        });
      } else {
        byPath.set(diffFile.filePath, {
          path: diffFile.filePath,
          change_type: diffFile.changeType,
          lines_added: diffFile.addedCount,
          lines_removed: diffFile.removedCount,
          purpose_summary: ""
        });
      }
    }

    // Ensure any remaining changed paths appear
    for (const fp of filesChanged) {
      const norm = fp.replace(/\\/g, "/").replace(/^\/+/, "");
      if (!norm || isEphemeralDiffPath(norm) || byPath.has(norm)) continue;
      byPath.set(norm, {
        path: norm,
        change_type: "modified",
        lines_added: 0,
        lines_removed: 0,
        purpose_summary: ""
      });
    }

    return Array.from(byPath.values());
  }, [dossier, parsedDiffFiles, filesChanged]);

  const hasAnyContent = Boolean(
    dossier ||
      effectiveProblemMd.trim() ||
      incidentTicket ||
      groundTruth ||
      parsedDiffFiles.length > 0 ||
      mergedFileSummaries.length > 0
  );

  const hiddenChecksList = useMemo(() => {
    if (dossier?.hidden_tests_explained && dossier.hidden_tests_explained.length > 0) {
      return dossier.hidden_tests_explained;
    }
    if (groundTruth?.hidden_verification_commands?.length) {
      return groundTruth.hidden_verification_commands.map(
        (cmd) => cmd.description || cmd.test_id
      );
    }
    return [];
  }, [dossier, groundTruth]);

  const rubricLevels: ProficiencyRubricLevel[] = dossier?.proficiency_rubric ?? [];

  const handleSaveProblemStatement = async () => {
    setSavingProblem(true);
    setSaveError(null);
    try {
      const cleaned = problemDraft.trim();
      await updateAssessmentPolicy(assessmentId, { problem_statement_md: cleaned });
      onProblemStatementSaved(cleaned);
      setEditingProblem(false);
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Failed to save problem statement.");
    } finally {
      setSavingProblem(false);
    }
  };

  if (!hasAnyContent) {
    return (
      <div className="flex-1 overflow-y-auto p-5 flex items-center justify-center bg-[#fafbfc]">
        <div className="max-w-sm w-full rounded-2xl border border-[#e4e7ec] bg-white p-6 text-center space-y-4 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
          <div className="w-11 h-11 rounded-2xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center mx-auto">
            <BookOpen className="w-5 h-5" />
          </div>
          <div className="space-y-1.5">
            <h3 className="text-sm font-semibold text-slate-900">Assessment Guide Not Ready Yet</h3>
            <p className="text-[13px] text-slate-500 leading-relaxed">
              Once a scenario is created, this handbook gives you a clear, readable Candidate
              Problem Brief, Evaluation Rubric, Private Solution Key, and File-by-File Diff.
            </p>
          </div>
          <button
            type="button"
            onClick={onAskAgentToBuildScenario}
            className="w-full px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center justify-center gap-2 transition shadow-sm"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Ask Agent to Build Scenario
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col min-h-0 bg-[#fafbfc]">
      {/* 4-Pill Editorial Sub-Navigation */}
      <div className="px-3.5 py-2.5 bg-white border-b border-[#e4e7ec] shrink-0">
        <div className="grid grid-cols-4 gap-1 p-1 rounded-xl bg-[#f4f6f9] border border-[#e4e7ec]/70">
          {SUB_TABS.map((tab) => {
            const active = subTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setSubTab(tab.id)}
                className={`px-2 py-1.5 rounded-lg text-[11px] font-medium text-center transition truncate ${
                  active
                    ? "bg-white text-slate-900 font-semibold shadow-sm ring-1 ring-slate-200/80"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Scrollable Editorial Body */}
      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4 min-h-0">
        {/* SUB-TAB 1: PROBLEM BRIEF */}
        {subTab === "brief" && (
          <>
            {saveError && (
              <div className="rounded-xl bg-rose-50 border border-rose-200/80 px-3.5 py-2.5 text-xs text-rose-700 flex items-center gap-2">
                <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                <span>{saveError}</span>
              </div>
            )}

            <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-3.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <SectionHeading
                title="Candidate Problem Statement"
                subtitle="Natural-language brief shown to candidates during the assessment."
                rightSlot={
                  !editingProblem ? (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setBriefLibraryOpen(true)}
                        className="px-2.5 py-1 rounded-lg bg-[#f8f9fb] hover:bg-indigo-50 border border-[#e4e7ec] hover:border-indigo-200 text-[11px] font-medium text-slate-700 hover:text-indigo-700 inline-flex items-center gap-1 transition"
                      >
                        <BookOpen className="w-3 h-3" />
                        Browse Library
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingProblem(true)}
                        className="px-2.5 py-1 rounded-lg bg-white hover:bg-slate-50 border border-[#e4e7ec] text-[11px] font-medium text-slate-700 inline-flex items-center gap-1 transition"
                      >
                        <Pencil className="w-3 h-3" />
                        Edit
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setProblemDraft(effectiveProblemMd);
                          setEditingProblem(false);
                          setSaveError(null);
                        }}
                        className="px-2.5 py-1 rounded-lg text-[11px] font-medium text-slate-500 hover:text-slate-800 hover:bg-slate-100 transition"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={savingProblem}
                        onClick={handleSaveProblemStatement}
                        className="px-3 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-[11px] font-semibold inline-flex items-center gap-1 transition"
                      >
                        <Save className="w-3 h-3" />
                        {savingProblem ? "Saving..." : "Save"}
                      </button>
                    </div>
                  )
                }
              />

              {editingProblem ? (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between text-[11px] text-slate-500">
                    <span>Supports Markdown headings, bullet lists, and emphasis.</span>
                    <button
                      type="button"
                      onClick={() => setBriefLibraryOpen(true)}
                      className="text-indigo-600 hover:text-indigo-800 font-medium inline-flex items-center gap-1"
                    >
                      <BookOpen className="w-3 h-3" />
                      Insert from Library
                    </button>
                  </div>
                  <textarea
                    rows={10}
                    value={problemDraft}
                    onChange={(e) => setProblemDraft(e.target.value)}
                    placeholder="Describe the customer or system context, observed impact, expected outcomes, and constraints in clear natural language..."
                    className="saas-input w-full p-3 text-[13px] leading-relaxed"
                  />
                </div>
              ) : effectiveProblemMd.trim() ? (
                <div className="pt-2 border-t border-slate-100 text-[13px] text-slate-700 leading-relaxed">
                  <MarkdownMessage content={effectiveProblemMd} />
                </div>
              ) : (
                <div className="rounded-lg bg-[#fafbfc] border border-dashed border-slate-200 p-4 text-center space-y-2">
                  <FileText className="w-4 h-4 text-slate-400 mx-auto" />
                  <p className="text-xs text-slate-500 leading-relaxed">
                    No problem statement written yet. Click{" "}
                    <span className="font-medium text-slate-700">Edit</span>, pick a template from{" "}
                    <span className="font-medium text-slate-700">Browse Library</span>, or ask the
                    Workspace Agent to author one.
                  </p>
                </div>
              )}
            </section>

            {/* Reported Impact & Acceptance Criteria (from Incident Ticket) */}
            {incidentTicket && (
              <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-4 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-0.5 min-w-0">
                    <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                      Incident Ticket Summary
                    </div>
                    <h4 className="text-[13px] font-semibold text-slate-900 leading-snug">
                      {incidentTicket.title}
                    </h4>
                  </div>
                  <span className="px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200/80 text-rose-700 font-mono text-[10px] font-semibold shrink-0">
                    {incidentTicket.severity}
                  </span>
                </div>

                {incidentTicket.observed_symptoms.length > 0 && (
                  <div className="space-y-2 pt-2 border-t border-slate-100">
                    <div className="text-xs font-semibold text-slate-800">Reported Impact</div>
                    <ul className="space-y-1.5">
                      {incidentTicket.observed_symptoms.map((sym, idx) => (
                        <li
                          key={idx}
                          className="flex items-start gap-2 text-[13px] text-slate-700 leading-relaxed"
                        >
                          <span className="w-1.5 h-1.5 rounded-full bg-amber-500 mt-2 shrink-0" />
                          <span>{sym}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {incidentTicket.acceptance_criteria.length > 0 && (
                  <div className="space-y-2 pt-2 border-t border-slate-100">
                    <div className="text-xs font-semibold text-slate-800">Acceptance Criteria</div>
                    <ul className="space-y-1.5">
                      {incidentTicket.acceptance_criteria.map((criterion, idx) => (
                        <li
                          key={idx}
                          className="flex items-start gap-2 text-[13px] text-slate-700 leading-relaxed"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 mt-1 shrink-0" />
                          <span>{criterion}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </section>
            )}
          </>
        )}

        {/* SUB-TAB 2: GUIDE & RUBRIC */}
        {subTab === "guide" && (
          <>
            {dossier?.title && (
              <div className="px-1 space-y-1">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-indigo-600">
                  Organizer Assessment Handbook
                </div>
                <h2 className="text-[15px] font-semibold text-slate-900 leading-snug">
                  {dossier.title}
                </h2>
              </div>
            )}

            {/* 01 · Executive Overview */}
            <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <SectionHeading
                indexLabel="01"
                title="Executive Overview"
                subtitle="Domain context and core engineering competencies evaluated."
              />
              {dossier?.executive_overview?.trim() ? (
                <div className="pt-1.5 border-t border-slate-100">
                  {renderProseParagraphs(dossier.executive_overview)}
                </div>
              ) : (
                <p className="text-xs text-slate-500 leading-relaxed pt-1">
                  Ask the Workspace Agent to finalize or refine this scenario to generate a full
                  executive overview.
                </p>
              )}
            </section>

            {/* 02 · What Was Built / Engineered */}
            <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <SectionHeading
                indexLabel="02"
                title="What Was Built / Engineered"
                subtitle="Plain-English narrative of the workspace architecture and engineered challenge."
              />
              {dossier?.what_was_built_or_injected?.trim() ? (
                <div className="pt-1.5 border-t border-slate-100">
                  {renderProseParagraphs(dossier.what_was_built_or_injected)}
                </div>
              ) : groundTruth?.root_cause_summary ? (
                <div className="pt-1.5 border-t border-slate-100">
                  {renderProseParagraphs(groundTruth.root_cause_summary)}
                </div>
              ) : (
                <p className="text-xs text-slate-500 leading-relaxed pt-1">
                  No scenario narrative recorded yet.
                </p>
              )}
            </section>

            {/* 03 · How Candidates Are Evaluated */}
            <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <SectionHeading
                indexLabel="03"
                title="How Candidates Are Evaluated"
                subtitle="Methodology across diagnosis, code quality, verification, and AI fluency."
              />
              {dossier?.how_candidate_is_evaluated?.trim() ? (
                <div className="pt-1.5 border-t border-slate-100">
                  {renderProseParagraphs(dossier.how_candidate_is_evaluated)}
                </div>
              ) : (
                <p className="text-[13px] text-slate-600 leading-relaxed pt-1">
                  Candidates are assessed on systematic root-cause investigation, correctness of
                  their fix against hidden verification checks, code craftsmanship, and disciplined
                  verification before submission.
                </p>
              )}
            </section>

            {/* 04 · Proficiency Rubric */}
            <section className="space-y-2.5">
              <div className="px-1">
                <SectionHeading
                  indexLabel="04"
                  title="Proficiency Rubric"
                  subtitle="Observable engineering signals across proficiency tiers."
                />
              </div>

              {rubricLevels.length > 0 ? (
                <div className="space-y-2.5">
                  {rubricLevels.map((tier, idx) => {
                    const accent = rubricAccent(tier.level, idx);
                    return (
                      <div
                        key={`${tier.level}-${idx}`}
                        className={`rounded-xl border ${accent.border} bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            <span className={`w-2 h-2 rounded-full shrink-0 ${accent.dot}`} />
                            <span className="text-[13px] font-semibold text-slate-900 truncate">
                              {tier.level}
                            </span>
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded-full border font-mono text-[10px] font-semibold shrink-0 ${accent.badge}`}
                          >
                            Score {tier.score_range}
                          </span>
                        </div>

                        {tier.signals.length > 0 && (
                          <ul className="space-y-1.5 pt-1 border-t border-slate-100">
                            {tier.signals.map((sig, sIdx) => (
                              <li
                                key={sIdx}
                                className="flex items-start gap-2 text-[13px] text-slate-700 leading-relaxed"
                              >
                                <Award className="w-3.5 h-3.5 text-slate-400 mt-1 shrink-0" />
                                <span>{sig}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="rounded-xl border border-[#e4e7ec] bg-white p-4 text-xs text-slate-500">
                  No structured rubric tiers generated yet. Ask the Workspace Agent to update the
                  assessment scenario to build a tailored 3-tier rubric.
                </div>
              )}
            </section>

            {/* 05 · Hidden Verification Coverage */}
            <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <SectionHeading
                indexLabel="05"
                title="Hidden Verification Coverage"
                subtitle="What automated private grading checks validate on submission."
              />
              {hiddenChecksList.length > 0 ? (
                <ul className="space-y-2 pt-1.5 border-t border-slate-100">
                  {hiddenChecksList.map((item, idx) => (
                    <li
                      key={idx}
                      className="flex items-start gap-2 text-[13px] text-slate-700 leading-relaxed"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 mt-1 shrink-0" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-slate-500 pt-1">
                  No hidden verification checks described yet.
                </p>
              )}
            </section>
          </>
        )}

        {/* SUB-TAB 3: SOLUTION KEY */}
        {subTab === "solution" && (
          <>
            {/* Subtle Privacy Banner */}
            <div className="rounded-xl border border-indigo-200/70 bg-indigo-50/55 px-3.5 py-2.5 flex items-center gap-2 text-xs text-indigo-900">
              <Lock className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
              <span className="font-medium">
                Private to Organizers — Never visible to candidates
              </span>
            </div>

            {/* Root-Cause & Reference Solution Walkthrough */}
            <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <SectionHeading
                title="Root-Cause & Reference Solution Walkthrough"
                subtitle="Technical explanation, canonical fix strategy, and edge cases."
              />

              {dossier?.reference_solution_walkthrough?.trim() ? (
                <div className="pt-2 border-t border-slate-100">
                  {renderProseParagraphs(dossier.reference_solution_walkthrough)}
                </div>
              ) : groundTruth ? (
                <div className="space-y-3 pt-2 border-t border-slate-100">
                  {groundTruth.root_cause_summary && (
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Root Cause
                      </div>
                      {renderProseParagraphs(groundTruth.root_cause_summary)}
                    </div>
                  )}
                  {groundTruth.canonical_fix_summary && (
                    <div className="space-y-1 pt-2 border-t border-slate-100">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Canonical Fix
                      </div>
                      {renderProseParagraphs(groundTruth.canonical_fix_summary)}
                    </div>
                  )}
                </div>
              ) : (
                <div className="rounded-lg bg-[#fafbfc] border border-dashed border-slate-200 p-4 text-center space-y-1.5">
                  <KeyRound className="w-4 h-4 text-slate-400 mx-auto" />
                  <p className="text-xs text-slate-500">
                    No reference solution walkthrough saved yet.
                  </p>
                </div>
              )}

              {/* Engineered Defects Breakdown if available */}
              {groundTruth?.defects && groundTruth.defects.length > 0 && (
                <div className="space-y-2 pt-3 border-t border-slate-100">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Engineered Defects ({groundTruth.defects.length})
                  </div>
                  <div className="space-y-2">
                    {groundTruth.defects.map((defect) => (
                      <div
                        key={defect.defect_id}
                        className="rounded-lg bg-[#fafbfc] border border-[#e4e7ec] p-3 space-y-1.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-slate-900 inline-flex items-center gap-1.5">
                            <ShieldAlert className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                            {defect.category}
                          </span>
                          <div className="flex flex-wrap items-center gap-1">
                            {defect.affected_files
                              .filter((f) => !isEphemeralDiffPath(f))
                              .map((fp) => (
                                <button
                                  key={fp}
                                  type="button"
                                  onClick={() => onOpenFile(fp)}
                                  className="px-1.5 py-0.5 rounded bg-white border border-[#e4e7ec] hover:border-indigo-300 font-mono text-[10px] text-slate-700 hover:text-indigo-700 transition"
                                >
                                  {fp}
                                </button>
                              ))}
                          </div>
                        </div>
                        <p className="text-xs text-slate-600 leading-relaxed">
                          {defect.symptom_description}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>

            {/* Expected Scientific Diagnostic Sequence */}
            {groundTruth?.expected_diagnostic_sequence &&
              groundTruth.expected_diagnostic_sequence.length > 0 && (
                <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
                  <SectionHeading
                    title="Expected Scientific Diagnostic Sequence"
                    subtitle="Ideal hypothesis-driven troubleshooting path."
                  />
                  <ol className="space-y-2.5 pt-2 border-t border-slate-100">
                    {groundTruth.expected_diagnostic_sequence.map((step, idx) => (
                      <li key={idx} className="flex items-start gap-2.5">
                        <span className="w-5 h-5 rounded-full bg-indigo-50 border border-indigo-200/80 text-indigo-700 font-mono text-[10px] font-semibold flex items-center justify-center shrink-0 mt-0.5">
                          {idx + 1}
                        </span>
                        <span className="text-[13px] text-slate-700 leading-relaxed">{step}</span>
                      </li>
                    ))}
                  </ol>
                </section>
              )}

            {/* Hidden Verification Commands */}
            {groundTruth?.hidden_verification_commands &&
              groundTruth.hidden_verification_commands.length > 0 && (
                <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
                  <SectionHeading
                    title="Hidden Verification Commands"
                    subtitle="Automated commands executed privately during grading."
                  />
                  <div className="space-y-2.5 pt-2 border-t border-slate-100">
                    {groundTruth.hidden_verification_commands.map((cmd) => (
                      <div
                        key={cmd.test_id}
                        className="rounded-lg bg-[#fafbfc] border border-[#e4e7ec] p-3 space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-slate-900 inline-flex items-center gap-1.5">
                            <Terminal className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                            <span className="font-mono">{cmd.test_id}</span>
                          </span>
                          {cmd.must_pass && (
                            <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 text-[10px] font-medium">
                              Required
                            </span>
                          )}
                        </div>
                        {cmd.description && (
                          <p className="text-xs text-slate-600 leading-relaxed">
                            {cmd.description}
                          </p>
                        )}
                        <div className="px-2.5 py-1.5 rounded-lg bg-white border border-[#e4e7ec] font-mono text-[11px] text-slate-800 overflow-x-auto">
                          {cmd.command.join(" ")}
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              )}
          </>
        )}

        {/* SUB-TAB 4: FILES & DIFF */}
        {subTab === "files" && (
          <>
            {/* Structured File Summary List */}
            <section className="rounded-xl border border-[#e4e7ec] bg-white p-4 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <SectionHeading
                title="Modified Workspace Files"
                subtitle="Summary of every file created or updated in this assessment."
                rightSlot={
                  <button
                    type="button"
                    onClick={onOpenDiff}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-semibold inline-flex items-center gap-1.5 transition"
                  >
                    <GitCompare className="w-3.5 h-3.5" />
                    Full Diff in Editor
                  </button>
                }
              />

              {mergedFileSummaries.length > 0 ? (
                <div className="space-y-2 pt-2 border-t border-slate-100">
                  {mergedFileSummaries.map((item) => {
                    const isDeleted = item.change_type === "deleted";
                    const badgeClass =
                      item.change_type === "created"
                        ? "bg-emerald-50 text-emerald-700 border-emerald-200/80"
                        : item.change_type === "deleted"
                        ? "bg-rose-50 text-rose-700 border-rose-200/80"
                        : "bg-amber-50 text-amber-700 border-amber-200/80";
                    const badgeLabel =
                      item.change_type === "created"
                        ? "Created"
                        : item.change_type === "deleted"
                        ? "Deleted"
                        : "Modified";

                    return (
                      <div
                        key={item.path}
                        className="rounded-lg border border-[#e4e7ec] bg-[#fafbfc] hover:bg-white hover:border-indigo-200/90 p-3 transition space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <button
                            type="button"
                            disabled={isDeleted}
                            onClick={() => !isDeleted && onOpenFile(item.path)}
                            className="flex items-center gap-1.5 min-w-0 text-left group disabled:cursor-default"
                          >
                            {item.change_type === "created" ? (
                              <FilePlus2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                            ) : item.change_type === "deleted" ? (
                              <FileMinus2 className="w-3.5 h-3.5 text-rose-600 shrink-0" />
                            ) : (
                              <FileCode2 className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                            )}
                            <span className="font-mono text-xs font-medium text-slate-900 group-hover:text-indigo-700 truncate">
                              {item.path}
                            </span>
                            {!isDeleted && (
                              <ExternalLink className="w-3 h-3 text-slate-400 opacity-0 group-hover:opacity-100 shrink-0 transition" />
                            )}
                          </button>

                          <div className="flex items-center gap-1.5 shrink-0">
                            <span
                              className={`px-1.5 py-0.5 rounded-full border text-[10px] font-semibold ${badgeClass}`}
                            >
                              {badgeLabel}
                            </span>
                            {(item.lines_added > 0 || item.lines_removed > 0) && (
                              <span className="font-mono text-[11px] inline-flex items-center gap-1">
                                {item.lines_added > 0 && (
                                  <span className="text-emerald-700 font-medium">
                                    +{item.lines_added}
                                  </span>
                                )}
                                {item.lines_removed > 0 && (
                                  <span className="text-rose-600 font-medium">
                                    -{item.lines_removed}
                                  </span>
                                )}
                              </span>
                            )}
                          </div>
                        </div>

                        {item.purpose_summary && (
                          <p className="text-xs text-slate-600 leading-relaxed pl-5">
                            {item.purpose_summary}
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="rounded-lg bg-[#fafbfc] border border-dashed border-slate-200 p-4 text-center space-y-1.5">
                  <Compass className="w-4 h-4 text-slate-400 mx-auto" />
                  <p className="text-xs text-slate-500">
                    No file changes recorded yet. Use the Workspace Agent or editor to modify files.
                  </p>
                </div>
              )}
            </section>

            {/* Expandable Inline Diff Viewer */}
            {parsedDiffFiles.length > 0 && (
              <section className="space-y-2.5">
                <button
                  type="button"
                  onClick={() => setInlineDiffExpanded((v) => !v)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50/80 flex items-center justify-between gap-2 transition"
                >
                  <span className="inline-flex items-center gap-2 text-xs font-semibold text-slate-800">
                    <FileDiff className="w-3.5 h-3.5 text-indigo-600" />
                    Inline Code Diff Preview
                  </span>
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500">
                    {inlineDiffExpanded ? "Hide" : "Show"}
                    {inlineDiffExpanded ? (
                      <ChevronDown className="w-3.5 h-3.5" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5" />
                    )}
                  </span>
                </button>

                {inlineDiffExpanded && (
                  <DiffViewerPanel
                    diffText={incidentDiff}
                    fileSummaries={mergedFileSummaries}
                    onOpenFile={onOpenFile}
                    compact
                  />
                )}
              </section>
            )}
          </>
        )}
      </div>

      <BriefTemplateLibraryModal
        open={briefLibraryOpen}
        initialTab="problems"
        onClose={() => setBriefLibraryOpen(false)}
        onApplyProblem={(content) => {
          setProblemDraft(content);
          setEditingProblem(true);
        }}
        onApplyGuidelines={async (content) => {
          await updateAssessmentPolicy(assessmentId, { assessment_guidelines_md: content }).catch(
            () => undefined
          );
        }}
        onApplyBundle={async (problemMd, guidelinesMd) => {
          setProblemDraft(problemMd);
          setEditingProblem(true);
          await updateAssessmentPolicy(assessmentId, {
            assessment_guidelines_md: guidelinesMd
          }).catch(() => undefined);
        }}
      />
    </div>
  );
};
