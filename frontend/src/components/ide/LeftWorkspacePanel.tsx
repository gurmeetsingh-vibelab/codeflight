import React, { useEffect, useState } from "react";
import {
  FileText,
  BookOpen,
  Files,
  PanelLeftClose,
  AlertTriangle,
  CheckSquare,
  Square,
  FilePlus,
  FolderPlus,
  GitBranch,
  KeyRound,
  Eye,
  EyeOff,
  Copy,
  Check,
  Sparkles
} from "lucide-react";
import { getSandboxInfo, SandboxGeminiInfo } from "../../api/client";
import { FileNode, IncidentTicket, SessionConfig } from "../../types/schemas";
import { MarkdownMessage } from "./MarkdownMessage";
import { VsCodeFileTree } from "./VsCodeFileTree";

export type LeftPanelTab = "problem" | "instructions" | "files";

interface Props {
  session: SessionConfig;
  ticket: IncidentTicket;
  files: FileNode[];
  activePath: string | null;
  changedFiles: string[];
  activeTab: LeftPanelTab;
  onTabChange: (tab: LeftPanelTab) => void;
  onSelectFile: (path: string) => void;
  onCreateFile: (path: string) => Promise<void>;
  onCreateFolder: (path: string) => Promise<void>;
  onRenameFile: (oldPath: string, newPath: string) => Promise<void>;
  onDeleteFile: (path: string) => Promise<void>;
  onRefreshFiles: () => void;
  onOpenDiff: () => void;
  onCollapse: () => void;
}

export const LeftWorkspacePanel: React.FC<Props> = ({
  session,
  ticket,
  files,
  activePath,
  changedFiles,
  activeTab,
  onTabChange,
  onSelectFile,
  onCreateFile,
  onCreateFolder,
  onRenameFile,
  onDeleteFile,
  onRefreshFiles,
  onOpenDiff,
  onCollapse
}) => {
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [sandboxInfo, setSandboxInfo] = useState<SandboxGeminiInfo | null>(null);
  const [revealKey, setRevealKey] = useState(false);
  const [copiedKey, setCopiedKey] = useState(false);
  const [createTrigger, setCreateTrigger] = useState<{
    kind: "file" | "folder";
    defaultValue?: string;
    nonce: number;
  } | null>(null);

  useEffect(() => {
    if (!session.sandbox_gemini_api_enabled) return;
    getSandboxInfo(session.session_id)
      .then(setSandboxInfo)
      .catch(() => {
        /* Fallback cleanly to session defaults */
      });
  }, [session.session_id, session.sandbox_gemini_api_enabled]);

  const handleCopyKey = async (value: string) => {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      setCopiedKey(true);
      window.setTimeout(() => setCopiedKey(false), 1800);
    } catch {
      /* Clipboard unavailable */
    }
  };

  const isEmptyProject =
    session.repo_source_type === "EMPTY_PROJECT" || session.role_track === "greenfield";
  const hasMinimalFiles =
    files.length === 0 ||
    (files.length <= 2 &&
      files.every((n) => n.type === "file" && (n.name === "README.md" || n.name === ".gitignore")));

  const checkedCount = Object.values(checked).filter(Boolean).length;
  const customProblemMd = session.problem_statement_md?.trim() ?? "";
  const customGuidelinesMd = session.assessment_guidelines_md?.trim() ?? "";
  const remainingPrompts =
    sandboxInfo?.remaining_prompts !== undefined && sandboxInfo.remaining_prompts !== null
      ? sandboxInfo.remaining_prompts
      : session.ai_prompt_budget;

  return (
    <div className="h-full flex flex-col bg-white text-xs">
      {/* Compact 36px Left Panel Header: Problem | Instructions | Files + Own Collapse */}
      <div className="h-9 px-2 bg-slate-50/80 border-b border-slate-200 flex items-center justify-between gap-1 shrink-0 select-none">
        <div className="flex items-center gap-0.5 h-full">
          <button
            type="button"
            onClick={() => onTabChange("problem")}
            className={`h-full px-2 flex items-center gap-1 border-b-2 text-[11px] transition ${
              activeTab === "problem"
                ? "border-slate-900 text-slate-900 font-semibold"
                : "border-transparent text-slate-500 hover:text-slate-900"
            }`}
          >
            <FileText className="w-3 h-3" /> Problem
          </button>
          <button
            type="button"
            onClick={() => onTabChange("instructions")}
            className={`h-full px-2 flex items-center gap-1 border-b-2 text-[11px] transition ${
              activeTab === "instructions"
                ? "border-slate-900 text-slate-900 font-semibold"
                : "border-transparent text-slate-500 hover:text-slate-900"
            }`}
          >
            <BookOpen className="w-3 h-3" /> Instructions
          </button>
          <button
            type="button"
            onClick={() => onTabChange("files")}
            className={`h-full px-2 flex items-center gap-1 border-b-2 text-[11px] transition ${
              activeTab === "files"
                ? "border-slate-900 text-slate-900 font-semibold"
                : "border-transparent text-slate-500 hover:text-slate-900"
            }`}
          >
            <Files className="w-3 h-3" /> Files
          </button>
        </div>

        <button
          type="button"
          title="Collapse Left Panel"
          onClick={onCollapse}
          className="p-1 rounded-md hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition"
        >
          <PanelLeftClose className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Tab 1: Complete Problem Statement */}
      {activeTab === "problem" && (
        <div className="flex-1 overflow-y-auto px-4 py-4 space-y-5">
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="px-2 py-0.5 rounded-md bg-rose-50 border border-rose-200/90 text-rose-700 font-semibold inline-flex items-center gap-1 text-[10px] tracking-wide">
                <AlertTriangle className="w-3 h-3" /> {ticket.severity}
              </span>
              <span className="font-mono text-[10px] text-slate-400 truncate">
                {ticket.ticket_id} · {ticket.source}
              </span>
            </div>
            <h2 className="text-[15px] font-semibold text-slate-900 leading-snug tracking-[-0.015em]">
              {ticket.title}
            </h2>
            <div className="text-[11px] text-slate-500">
              Environment:{" "}
              <span className="font-mono text-slate-700 bg-slate-100 px-1.5 py-0.5 rounded">
                {ticket.environment}
              </span>
            </div>
          </div>

          {customProblemMd && (
            <section className="space-y-2 pt-4 border-t border-slate-100">
              <h3 className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Problem Statement
              </h3>
              <MarkdownMessage content={customProblemMd} />
            </section>
          )}

          {ticket.observed_symptoms.length > 0 && (
            <section className="space-y-2 pt-4 border-t border-slate-100">
              <h3 className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Observed Symptoms
              </h3>
              <ul className="list-disc pl-4 space-y-1.5 text-[12px] text-slate-700 leading-relaxed">
                {ticket.observed_symptoms.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </section>
          )}

          {ticket.reproduction_clues.length > 0 && (
            <section className="space-y-2 pt-4 border-t border-slate-100">
              <h3 className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Investigation Clues
              </h3>
              <ul className="list-disc pl-4 space-y-1.5 text-[12px] text-slate-600 leading-relaxed">
                {ticket.reproduction_clues.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            </section>
          )}

          {ticket.acceptance_criteria.length > 0 && (
            <section className="space-y-2.5 pt-4 border-t border-slate-100">
              <div className="flex items-center justify-between">
                <h3 className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Acceptance Criteria
                </h3>
                <span className="font-mono text-[10px] text-slate-400">
                  {checkedCount}/{ticket.acceptance_criteria.length}
                </span>
              </div>
              <div className="space-y-2">
                {ticket.acceptance_criteria.map((c, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setChecked((p) => ({ ...p, [i]: !p[i] }))}
                    className="w-full flex items-start gap-2 text-left text-[12px] text-slate-700 hover:text-slate-900 leading-relaxed transition"
                  >
                    {checked[i] ? (
                      <CheckSquare className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                    ) : (
                      <Square className="w-3.5 h-3.5 text-slate-300 shrink-0 mt-0.5" />
                    )}
                    <span className={checked[i] ? "line-through text-slate-400" : ""}>{c}</span>
                  </button>
                ))}
              </div>
            </section>
          )}
        </div>
      )}

      {/* Tab 2: Clean Editorial Instructions & Developer API Access */}
      {activeTab === "instructions" && (
        <div className="flex-1 overflow-y-auto px-4 py-4 space-y-5">
          {/* Editorial Overview or Organizer Custom Guidelines */}
          <section className="space-y-2">
            <h3 className="text-[14px] font-semibold text-slate-900 tracking-[-0.01em]">
              Assessment Guidelines
            </h3>
            {customGuidelinesMd ? (
              <MarkdownMessage content={customGuidelinesMd} />
            ) : (
              <p className="text-[12px] text-slate-600 leading-relaxed">
                Approach this problem the way you work in production. Your submission is evaluated
                on root-cause accuracy, code quality, verification rigor, and engineering judgment.
              </p>
            )}
          </section>

          {/* Clean Hairline Metadata Grid */}
          <section className="pt-4 border-t border-slate-100 grid grid-cols-3 gap-2">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400 font-medium">
                Time Limit
              </div>
              <div className="mt-0.5 text-[12px] font-semibold text-slate-900">
                {session.time_limit_minutes ?? 60} min
              </div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400 font-medium">
                Track
              </div>
              <div className="mt-0.5 text-[12px] font-semibold text-slate-900 uppercase font-mono">
                {session.role_track}
              </div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400 font-medium">
                AI Budget
              </div>
              <div className="mt-0.5 text-[12px] font-semibold text-slate-900">
                {remainingPrompts !== null && remainingPrompts !== undefined
                  ? `${remainingPrompts} left`
                  : "Unlimited"}
              </div>
            </div>
          </section>

          {/* Workspace Capabilities (shown when using default guidelines) */}
          {!customGuidelinesMd && (
            <section className="pt-4 border-t border-slate-100 space-y-2">
              <h4 className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Workspace Tools
              </h4>
              <ul className="space-y-1.5 text-[12px] text-slate-600 leading-relaxed">
                <li>
                  <span className="font-medium text-slate-800">Editor &amp; Explorer:</span> Create,
                  rename, and edit files, then review{" "}
                  <span className="font-mono text-[11px] text-slate-800">Git Diff</span> before
                  submitting.
                </li>
                <li>
                  <span className="font-medium text-slate-800">Terminal:</span> Run tests, linters,
                  git commands, or your own automation scripts.
                </li>
                {session.ai_harness_enabled && (
                  <li>
                    <span className="font-medium text-slate-800">AI Assistant:</span> Use the right
                    chat panel to brainstorm architecture, debug edge cases, or review ideas.
                  </li>
                )}
              </ul>
            </section>
          )}

          {/* Gemini API Key (Optional) */}
          {sandboxInfo?.enabled && sandboxInfo.api_key && (
            <section className="pt-4 border-t border-slate-100 space-y-2.5">
              <h4 className="text-[12px] font-semibold text-slate-900 flex items-center gap-1.5">
                <KeyRound className="w-3.5 h-3.5 text-indigo-600" />
                Gemini API Key
              </h4>
              <p className="text-[11px] text-slate-500 leading-relaxed">
                Provided by your organizer for optional use in scripts or workflows (exported in
                terminal as <code className="font-mono text-slate-700">CANDIDATE_GEMINI_API_KEY</code>).
              </p>
              <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50/70 px-2.5 py-1.5">
                <code className="flex-1 min-w-0 truncate font-mono text-[11px] text-slate-800 select-all">
                  {revealKey ? sandboxInfo.api_key : "••••••••••••"}
                </code>
                <button
                  type="button"
                  onClick={() => setRevealKey((v) => !v)}
                  title={revealKey ? "Hide API Key" : "Reveal API Key"}
                  className="p-1 rounded hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition shrink-0"
                >
                  {revealKey ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                </button>
                <button
                  type="button"
                  onClick={() => handleCopyKey(sandboxInfo.api_key ?? "")}
                  title="Copy API Key"
                  className="p-1 rounded hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition shrink-0"
                >
                  {copiedKey ? (
                    <Check className="w-3.5 h-3.5 text-emerald-600" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                </button>
              </div>
            </section>
          )}
        </div>
      )}

      {/* Tab 3: VS Code-Grade Project Files Explorer */}
      {activeTab === "files" && (
        <div className="flex-1 flex flex-col min-h-0">
          <VsCodeFileTree
            files={files}
            activePath={activePath}
            changedFiles={changedFiles}
            onSelectFile={onSelectFile}
            onCreateFile={onCreateFile}
            onCreateFolder={onCreateFolder}
            onRenameFile={onRenameFile}
            onDeleteFile={onDeleteFile}
            onRefreshFiles={onRefreshFiles}
            externalCreateTrigger={createTrigger}
          />

          {(files.length === 0 || (isEmptyProject && hasMinimalFiles)) && (
            <div className="m-3 p-3.5 rounded-xl bg-slate-50 border border-dashed border-slate-300 text-center space-y-2.5 shrink-0">
              <div className="w-8 h-8 mx-auto rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center">
                <Sparkles className="w-4 h-4" />
              </div>
              <div className="space-y-0.5">
                <div className="font-semibold text-slate-800">
                  {isEmptyProject ? "Clean Greenfield Workspace" : "No Files Yet"}
                </div>
                <p className="text-[11px] text-slate-500 leading-relaxed">
                  Scaffold your project structure from scratch with files, folders, and tests.
                </p>
              </div>
              <div className="flex items-center justify-center gap-1.5 pt-0.5">
                <button
                  type="button"
                  onClick={() =>
                    setCreateTrigger({
                      kind: "file",
                      defaultValue: "src/main.py",
                      nonce: Date.now()
                    })
                  }
                  className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold text-[11px] inline-flex items-center gap-1"
                >
                  <FilePlus className="w-3 h-3" /> Start File
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setCreateTrigger({
                      kind: "folder",
                      defaultValue: "src",
                      nonce: Date.now()
                    })
                  }
                  className="px-2.5 py-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 font-semibold text-[11px] inline-flex items-center gap-1"
                >
                  <FolderPlus className="w-3 h-3" /> New Folder
                </button>
              </div>
            </div>
          )}

          {changedFiles.length > 0 && (
            <button
              type="button"
              onClick={onOpenDiff}
              className="px-3 py-2 border-t border-slate-200 bg-slate-50 hover:bg-slate-100 text-[11px] font-medium text-slate-700 flex items-center justify-between shrink-0 transition"
            >
              <span className="flex items-center gap-1.5">
                <GitBranch className="w-3 h-3 text-indigo-600" /> Modified Files
              </span>
              <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-mono font-bold text-[10px]">
                {changedFiles.length}
              </span>
            </button>
          )}
        </div>
      )}
    </div>
  );
};
