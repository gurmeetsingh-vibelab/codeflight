import React, { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Eye,
  EyeOff,
  FileArchive,
  FileCode2,
  FileText,
  FolderOpen,
  FolderPlus,
  FolderUp,
  GitBranch,
  KeyRound,
  Loader2,
  Sparkles,
  Trash2
} from "lucide-react";
import {
  createAssessment,
  initAssessmentStage,
  PreparedUploadFile,
  prepareProjectUploadFiles,
  uploadAssessmentStage
} from "../../api/organizerApi";
import { AssessmentItem, TaskType } from "../../types/organizer";
import { RepoSourceType, RoleTrack } from "../../types/schemas";
import { TemplateLibraryModal, TemplateLibraryTab } from "./TemplateLibraryModal";

interface Props {
  onCreated: (assessment: AssessmentItem) => void;
  onPreviewCandidate?: (inviteCode: string) => void;
}

const ROLE_TRACK_OPTIONS: Array<{ id: RoleTrack; label: string; hint: string }> = [
  { id: "sde", label: "SDE", hint: "Backend & Systems" },
  { id: "devops", label: "DevOps / SRE", hint: "Infra & Reliability" },
  { id: "security", label: "AppSec", hint: "Security & Auth" },
  { id: "qa", label: "QA", hint: "Test & Quality" },
  { id: "mlops", label: "MLOps", hint: "ML Pipelines" },
  { id: "aiops", label: "AIOps", hint: "Alert & Triage" },
  { id: "greenfield", label: "Greenfield", hint: "New Project" }
];

const TASK_TYPE_OPTIONS: Array<{ id: TaskType; label: string }> = [
  { id: "BUG_FIX", label: "Bug Fix — Production Defect Investigation" },
  { id: "FEATURE_IMPROVEMENT", label: "Feature Improvement — Code & Capability Extension" },
  { id: "ARCHITECTURE_DESIGN", label: "Architecture Design — Refactor & System Design" },
  { id: "NEW_PROJECT", label: "New Project from Scratch — Greenfield Build" },
  { id: "PIPELINE_FLOW_BUG", label: "Pipeline / Flow Failure — ML, Alert & Data Flows" }
];

type SelectableRepoSource = "GITHUB_URL" | "UPLOADED_FOLDER" | "EMPTY_PROJECT";

const REPO_SOURCE_CARDS: Array<{
  id: SelectableRepoSource;
  label: string;
  description: string;
  icon: React.ReactNode;
}> = [
  {
    id: "GITHUB_URL",
    label: "GitHub Repository",
    description: "Paste a public GitHub URL; auto-clones into Workspace Studio.",
    icon: <GitBranch className="w-4 h-4" />
  },
  {
    id: "UPLOADED_FOLDER",
    label: "Upload Project Folder",
    description: "Pick a local project directory or .zip archive to stage.",
    icon: <FolderUp className="w-4 h-4" />
  },
  {
    id: "EMPTY_PROJECT",
    label: "Blank Workspace",
    description: "Start with an empty workspace and author files directly.",
    icon: <FolderPlus className="w-4 h-4" />
  }
];

const MODEL_SUGGESTIONS = ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"];

export const CreateAssessmentForm: React.FC<Props> = ({ onCreated }) => {
  const [title, setTitle] = useState("Senior Backend Concurrency & Cache Investigation");
  const [orgName, setOrgName] = useState("Acme Engineering");
  const [roleTrack, setRoleTrack] = useState<RoleTrack>("sde");
  const [taskType, setTaskType] = useState<TaskType>("BUG_FIX");
  const [sourceType, setSourceType] = useState<SelectableRepoSource>("GITHUB_URL");
  const [repoRef, setRepoRef] = useState("");
  const [timeLimit, setTimeLimit] = useState(60);
  const [promptBudget, setPromptBudget] = useState(15);

  // Upload Project Folder / .zip state
  const [uploadFiles, setUploadFiles] = useState<PreparedUploadFile[]>([]);
  const [uploadLabel, setUploadLabel] = useState<string>("");
  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const zipInputRef = useRef<HTMLInputElement | null>(null);

  // Candidate AI & API Provisioning
  const [aiHarnessEnabled, setAiHarnessEnabled] = useState(true);
  const [geminiModel, setGeminiModel] = useState("gemini-2.5-flash");
  const [chatInstructions, setChatInstructions] = useState(
    "Guide the candidate with targeted questions and conceptual explanations. Do not paste complete drop-in solutions."
  );
  const [chatSkillMd, setChatSkillMd] = useState("");
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [libraryTab, setLibraryTab] = useState<TemplateLibraryTab>("bundles");
  const [appliedTemplateBanner, setAppliedTemplateBanner] = useState<string | null>(null);
  const [sandboxGeminiEnabled, setSandboxGeminiEnabled] = useState(true);
  const [candidateApiKey, setCandidateApiKey] = useState("");
  const [showApiKey, setShowApiKey] = useState(false);

  // Assessment Content (Markdown)
  const [problemStatementMd, setProblemStatementMd] = useState("");
  const [assessmentGuidelinesMd, setAssessmentGuidelinesMd] = useState("");

  const [loading, setLoading] = useState(false);
  const [stageStatus, setStageStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [partialAssessment, setPartialAssessment] = useState<AssessmentItem | null>(null);

  // Set non-standard directory attributes cleanly without TS warnings
  useEffect(() => {
    const input = folderInputRef.current;
    if (input) {
      input.setAttribute("webkitdirectory", "");
      input.setAttribute("directory", "");
    }
  }, [sourceType]);

  const handleTrackChange = (next: RoleTrack) => {
    setRoleTrack(next);
    if (next === "greenfield") {
      setTaskType("NEW_PROJECT");
    } else if (next === "mlops" || next === "aiops") {
      setTaskType("PIPELINE_FLOW_BUG");
    }
  };

  const handleSourceTypeChange = (next: SelectableRepoSource) => {
    setSourceType(next);
    setError(null);
    if (next === "EMPTY_PROJECT") {
      setRepoRef("empty");
    } else if (next === "UPLOADED_FOLDER") {
      setRepoRef("uploaded");
    } else if (repoRef === "empty" || repoRef === "uploaded") {
      setRepoRef("");
    }
  };

  const applySelectedFiles = (fileList: FileList | File[], kind: "folder" | "zip" | "drop") => {
    const raw = Array.from(fileList);
    if (raw.length === 0) return;

    const prepared = prepareProjectUploadFiles(raw);
    if (prepared.length === 0) {
      setError(
        "No valid project files found after excluding .git, node_modules, and cache directories."
      );
      return;
    }

    setError(null);
    setUploadFiles(prepared);

    if (prepared.length === 1 && prepared[0].file.name.toLowerCase().endsWith(".zip")) {
      setUploadLabel(prepared[0].file.name);
    } else if (kind === "folder") {
      const firstRawPath = (
        raw[0] as File & { webkitRelativePath?: string }
      ).webkitRelativePath;
      const rootFolder = firstRawPath?.split("/")[0] || "Selected Project Folder";
      setUploadLabel(rootFolder);
    } else {
      setUploadLabel("Dropped Project Files");
    }
  };

  const handleClearUpload = () => {
    setUploadFiles([]);
    setUploadLabel("");
    if (folderInputRef.current) folderInputRef.current.value = "";
    if (zipInputRef.current) zipInputRef.current.value = "";
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDraggingOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      applySelectedFiles(e.dataTransfer.files, "drop");
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setPartialAssessment(null);

    if (sourceType === "GITHUB_URL" && !repoRef.trim()) {
      setError("Please enter a public GitHub repository URL (e.g. https://github.com/org/repo).");
      return;
    }

    if (sourceType === "UPLOADED_FOLDER" && uploadFiles.length === 0) {
      setError(
        "Please select a local project folder or .zip archive before creating the assessment."
      );
      return;
    }

    setLoading(true);
    setStageStatus("Creating assessment record...");

    try {
      const ref =
        sourceType === "EMPTY_PROJECT"
          ? "empty"
          : sourceType === "UPLOADED_FOLDER"
          ? "uploaded"
          : repoRef.trim();

      const item = await createAssessment({
        title: title.trim(),
        organization_name: orgName.trim(),
        role_track: roleTrack,
        task_type: taskType,
        repo_source_type: sourceType as RepoSourceType,
        repo_source_ref: ref,
        time_limit_minutes: timeLimit,
        ai_harness_enabled: aiHarnessEnabled,
        sandbox_gemini_api_enabled: sandboxGeminiEnabled,
        candidate_chat_instructions: chatInstructions.trim(),
        candidate_chat_skill_md: chatSkillMd.trim(),
        candidate_chat_skills: [],
        candidate_gemini_model: geminiModel.trim() || "gemini-2.5-flash",
        candidate_api_key: candidateApiKey.trim() || null,
        allow_direct_coding_agent: false,
        ai_prompt_budget: promptBudget,
        problem_statement_md: problemStatementMd.trim(),
        assessment_guidelines_md: assessmentGuidelinesMd.trim(),
        custom_instructions: ""
      });

      // Stage workspace directly into Organizer Workspace Studio
      try {
        if (sourceType === "UPLOADED_FOLDER") {
          setStageStatus(
            `Uploading ${uploadFiles.length} ${
              uploadFiles.length === 1 ? "file" : "files"
            } into Organizer Workspace Studio...`
          );
          await uploadAssessmentStage(item.assessment_id, uploadFiles);
        } else {
          setStageStatus(
            sourceType === "GITHUB_URL"
              ? "Cloning GitHub repository into Organizer Workspace Studio..."
              : "Initializing Blank Workspace Studio..."
          );
          await initAssessmentStage(item.assessment_id);
        }

        const readyAssessment: AssessmentItem = {
          ...item,
          staged_ready: true,
          scenario_injected: false
        };
        onCreated(readyAssessment);
      } catch (stageErr) {
        setPartialAssessment(item);
        setError(
          `Assessment "${item.title}" was created (${item.invite_code}), but initial repository staging failed: ${
            stageErr instanceof Error ? stageErr.message : "Unknown staging error"
          }. You can still open Workspace Studio to upload or retry.`
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create assessment");
    } finally {
      setLoading(false);
      setStageStatus(null);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="max-w-4xl space-y-6">
      {/* Section 1: Assessment Profile & Scope */}
      <section className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
        <div className="flex items-start justify-between gap-4 pb-4 border-b border-[#f2f4f7]">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
              Step 1 · Campaign Details
            </div>
            <h2 className="text-base font-semibold text-slate-900 mt-0.5">
              Assessment Identity &amp; Engineering Track
            </h2>
          </div>
          <span className="px-2.5 py-1 rounded-full bg-slate-50 border border-[#e4e7ec] text-[11px] font-medium text-slate-600">
            Evaluation Mode
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Assessment Title
            </label>
            <input
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="saas-input w-full px-3.5 py-2.5 rounded-xl text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Company or University
            </label>
            <input
              required
              value={orgName}
              onChange={(e) => setOrgName(e.target.value)}
              className="saas-input w-full px-3.5 py-2.5 rounded-xl text-sm"
            />
          </div>
        </div>

        <div className="space-y-2">
          <label className="block text-xs font-medium text-slate-700">Role Track</label>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
            {ROLE_TRACK_OPTIONS.map((t) => {
              const active = roleTrack === t.id;
              return (
                <button
                  type="button"
                  key={t.id}
                  onClick={() => handleTrackChange(t.id)}
                  className={`py-2.5 px-3 rounded-xl border text-left transition ${
                    active
                      ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                      : "border-[#e4e7ec] bg-white text-slate-700 hover:bg-slate-50 hover:border-slate-300"
                  }`}
                >
                  <div className="text-xs font-semibold leading-tight">{t.label}</div>
                  <div
                    className={`text-[10px] mt-0.5 truncate ${
                      active ? "text-slate-300" : "text-slate-400"
                    }`}
                  >
                    {t.hint}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* Section 2: Task, Repository Source & Constraints */}
      <section className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
        <div className="pb-4 border-b border-[#f2f4f7]">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
            Step 2 · Environment &amp; Limits
          </div>
          <h2 className="text-base font-semibold text-slate-900 mt-0.5">
            Repository Source, Task Scenario &amp; Quotas
          </h2>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1.5">
            Engineering Task Type
          </label>
          <select
            value={taskType}
            onChange={(e) => setTaskType(e.target.value as TaskType)}
            className="saas-input w-full px-3.5 py-2.5 rounded-xl text-sm bg-white"
          >
            {TASK_TYPE_OPTIONS.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        {/* 3 Real-World Repository Source Options */}
        <div className="space-y-2">
          <label className="block text-xs font-medium text-slate-700">Repository Source</label>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {REPO_SOURCE_CARDS.map((card) => {
              const active = sourceType === card.id;
              return (
                <button
                  type="button"
                  key={card.id}
                  onClick={() => handleSourceTypeChange(card.id)}
                  className={`p-4 rounded-xl border text-left transition flex flex-col gap-2 ${
                    active
                      ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                      : "border-[#e4e7ec] bg-white text-slate-800 hover:bg-slate-50 hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`p-1.5 rounded-lg ${
                        active
                          ? "bg-white/15 text-indigo-200"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {card.icon}
                    </span>
                    <span className="text-xs font-semibold">{card.label}</span>
                  </div>
                  <p
                    className={`text-[11px] leading-relaxed ${
                      active ? "text-slate-300" : "text-slate-500"
                    }`}
                  >
                    {card.description}
                  </p>
                </button>
              );
            })}
          </div>
        </div>

        {/* Source-specific input */}
        {sourceType === "GITHUB_URL" && (
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Public GitHub Repository URL
            </label>
            <input
              required
              value={repoRef}
              onChange={(e) => setRepoRef(e.target.value)}
              placeholder="https://github.com/org/repo"
              className="saas-input w-full px-3.5 py-2.5 rounded-xl text-sm font-mono"
            />
            <p className="text-[11px] text-slate-400 mt-1">
              Auto-clones cleanly into the Organizer Workspace Studio on create so you can browse
              files and inject a realistic scenario before candidates join.
            </p>
          </div>
        )}

        {sourceType === "UPLOADED_FOLDER" && (
          <div className="space-y-2.5">
            <label className="block text-xs font-medium text-slate-700">
              Upload Project Folder or .zip Archive
            </label>

            {/* Hidden inputs for folder directory & .zip archive */}
            <input
              ref={folderInputRef}
              type="file"
              multiple
              className="hidden"
              onChange={(e) => {
                if (e.target.files) applySelectedFiles(e.target.files, "folder");
              }}
            />
            <input
              ref={zipInputRef}
              type="file"
              accept=".zip,application/zip"
              className="hidden"
              onChange={(e) => {
                if (e.target.files) applySelectedFiles(e.target.files, "zip");
              }}
            />

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDraggingOver(true);
              }}
              onDragLeave={() => setIsDraggingOver(false)}
              onDrop={handleDrop}
              className={`rounded-xl border-2 border-dashed p-5 transition ${
                isDraggingOver
                  ? "border-indigo-500 bg-indigo-50/50"
                  : uploadFiles.length > 0
                  ? "border-emerald-300 bg-emerald-50/40"
                  : "border-[#d0d5dd] bg-slate-50/60 hover:border-slate-400"
              }`}
            >
              {uploadFiles.length > 0 ? (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="w-9 h-9 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0">
                      <CheckCircle2 className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-slate-900 truncate">
                        {uploadLabel}
                      </div>
                      <div className="text-[11px] text-emerald-700 font-medium mt-0.5">
                        {uploadFiles.length === 1 &&
                        uploadFiles[0].file.name.toLowerCase().endsWith(".zip")
                          ? `1 .zip archive selected (${Math.max(
                              1,
                              Math.round(uploadFiles[0].file.size / 1024)
                            )} KB) — ready to upload`
                          : `${uploadFiles.length} project ${
                              uploadFiles.length === 1 ? "file" : "files"
                            } selected — ready to stage in Studio`}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => folderInputRef.current?.click()}
                      className="px-3 py-1.5 rounded-lg border border-[#d0d5dd] bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 transition"
                    >
                      Change Folder
                    </button>
                    <button
                      type="button"
                      onClick={handleClearUpload}
                      className="p-1.5 rounded-lg border border-rose-200 bg-white hover:bg-rose-50 text-rose-600 transition"
                      title="Clear selected files"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ) : (
                <div className="text-center space-y-3">
                  <div className="w-10 h-10 rounded-xl bg-white border border-[#e4e7ec] text-indigo-600 flex items-center justify-center mx-auto shadow-xs">
                    <FolderUp className="w-5 h-5" />
                  </div>
                  <div>
                    <div className="text-xs font-semibold text-slate-900">
                      Drop a .zip archive or choose a local project folder
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      Automatically excludes .git, node_modules, and cache directories.
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
                    <button
                      type="button"
                      onClick={() => folderInputRef.current?.click()}
                      className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
                    >
                      <FolderOpen className="w-3.5 h-3.5" />
                      Select Project Folder
                    </button>
                    <button
                      type="button"
                      onClick={() => zipInputRef.current?.click()}
                      className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold inline-flex items-center gap-1.5 transition"
                    >
                      <FileArchive className="w-3.5 h-3.5 text-indigo-600" />
                      Choose .zip Archive
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {sourceType === "EMPTY_PROJECT" && (
          <div className="p-3.5 rounded-xl bg-slate-50 border border-[#e4e7ec] text-xs text-slate-600 flex items-center gap-2.5">
            <FolderPlus className="w-4 h-4 text-indigo-600 shrink-0" />
            <span>
              Creates a clean blank workspace in the Organizer Workspace Studio where you (or
              candidates) can create files and folders directly.
            </span>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Time Limit (minutes)
            </label>
            <input
              type="number"
              min={15}
              max={180}
              value={timeLimit}
              onChange={(e) => setTimeLimit(Number(e.target.value))}
              className="saas-input w-full px-3.5 py-2.5 rounded-xl text-sm font-mono"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              AI Prompt Budget
            </label>
            <input
              type="number"
              min={1}
              max={200}
              value={promptBudget}
              onChange={(e) => setPromptBudget(Number(e.target.value))}
              className="saas-input w-full px-3.5 py-2.5 rounded-xl text-sm font-mono"
            />
          </div>
        </div>
      </section>

      {/* Section 3: AI Assistant & API Access */}
      <section className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
        <div className="pb-4 border-b border-[#f2f4f7] flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
              Step 3 · AI Assistant &amp; API Access
            </div>
            <h2 className="text-base font-semibold text-slate-900 mt-0.5">
              Assistant Configuration &amp; Workspace API Key
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Configure the candidate AI assistant model, system instructions, skill document, and
              optional Gemini API key.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setLibraryTab("bundles");
              setLibraryOpen(true);
            }}
            className="px-3.5 py-2 rounded-xl border border-indigo-200 bg-indigo-50/70 hover:bg-indigo-100/70 text-indigo-700 text-xs font-semibold inline-flex items-center gap-1.5 transition shrink-0"
          >
            <BookOpen className="w-3.5 h-3.5" />
            Template Library
          </button>
        </div>

        {appliedTemplateBanner && (
          <div className="px-3.5 py-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
              {appliedTemplateBanner}
            </span>
            <button
              type="button"
              onClick={() => setAppliedTemplateBanner(null)}
              className="text-[11px] font-medium text-emerald-700 hover:underline"
            >
              Dismiss
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          <label className="flex items-start gap-3 p-4 rounded-xl bg-slate-50/70 border border-[#e4e7ec] hover:border-slate-300 cursor-pointer transition">
            <input
              type="checkbox"
              checked={aiHarnessEnabled}
              onChange={(e) => setAiHarnessEnabled(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            <div className="space-y-0.5">
              <div className="text-xs font-semibold text-slate-900">AI Chat Assistant</div>
              <div className="text-[11px] text-slate-500 leading-relaxed">
                Allow candidates to chat with an AI assistant guided by your instructions.
              </div>
            </div>
          </label>

          <label className="flex items-start gap-3 p-4 rounded-xl bg-slate-50/70 border border-[#e4e7ec] hover:border-slate-300 cursor-pointer transition">
            <input
              type="checkbox"
              checked={sandboxGeminiEnabled}
              onChange={(e) => setSandboxGeminiEnabled(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            <div className="space-y-0.5">
              <div className="text-xs font-semibold text-slate-900">Provide Gemini API Key</div>
              <div className="text-[11px] text-slate-500 leading-relaxed">
                Give candidates access to your Gemini API key for custom scripts or workflows.
              </div>
            </div>
          </label>
        </div>

        {/* Free-type Model Input */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">Model</label>
            <input
              type="text"
              list="create-gemini-model-suggestions"
              value={geminiModel}
              onChange={(e) => setGeminiModel(e.target.value)}
              placeholder="e.g. gemini-2.5-flash"
              className="saas-input w-full px-3.5 py-2.5 rounded-xl text-xs font-mono"
            />
            <datalist id="create-gemini-model-suggestions">
              {MODEL_SUGGESTIONS.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
            <p className="text-[11px] text-slate-400 mt-1">
              Choose a suggested model or type any Gemini model identifier.
            </p>
          </div>

          {/* Gemini API Key (Optional) */}
          <div className={!sandboxGeminiEnabled ? "opacity-55" : ""}>
            <div className="flex items-center justify-between gap-2 mb-1.5">
              <label className="text-xs font-medium text-slate-700 flex items-center gap-1.5">
                <KeyRound className="w-3.5 h-3.5 text-indigo-600" />
                Gemini API Key (Optional)
              </label>
              <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-slate-50 border border-[#e4e7ec] text-slate-600">
                {candidateApiKey.trim() ? "Configured" : "Optional"}
              </span>
            </div>
            <div className="relative">
              <input
                type={showApiKey ? "text" : "password"}
                disabled={!sandboxGeminiEnabled}
                value={candidateApiKey}
                onChange={(e) => setCandidateApiKey(e.target.value)}
                autoComplete="off"
                placeholder="Paste your Gemini API key..."
                className="saas-input w-full pl-3.5 pr-10 py-2.5 rounded-xl text-xs font-mono disabled:bg-slate-100"
              />
              <button
                type="button"
                disabled={!sandboxGeminiEnabled}
                onClick={() => setShowApiKey((v) => !v)}
                title={showApiKey ? "Hide API key" : "Show API key"}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 rounded text-slate-400 hover:text-slate-700 disabled:opacity-40"
              >
                {showApiKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            <p className="text-[11px] text-slate-400 mt-1">
              Exported in the candidate workspace for custom scripts or workflows.
            </p>
          </div>
        </div>

        {/* System Instructions */}
        <div>
          <div className="flex items-center justify-between gap-2 mb-1.5">
            <label className="text-xs font-medium text-slate-700 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
              System Instructions
            </label>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  setLibraryTab("instructions");
                  setLibraryOpen(true);
                }}
                className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1"
              >
                <BookOpen className="w-3 h-3" />
                Browse Instruction Templates
              </button>
              <span className="text-[11px] font-mono text-slate-400">
                {chatInstructions.length} / 3000
              </span>
            </div>
          </div>
          <textarea
            rows={4}
            maxLength={3000}
            value={chatInstructions}
            onChange={(e) => setChatInstructions(e.target.value)}
            placeholder="Describe how the candidate AI assistant should guide candidates, what topics it should cover, and what it should avoid..."
            className="saas-input w-full px-3.5 py-2.5 rounded-lg text-[13px] leading-relaxed"
          />
          <p className="text-[11px] text-slate-400 mt-1">
            Applied privately on the server; never shown to candidates.
          </p>
        </div>

        {/* Assistant Skill File (SKILL.md) */}
        <div>
          <div className="flex items-center justify-between gap-2 mb-1.5">
            <label className="text-xs font-medium text-slate-700 flex items-center gap-1.5">
              <FileCode2 className="w-3.5 h-3.5 text-indigo-600" />
              Assistant Skill File
              <span className="px-1.5 py-0.5 rounded bg-slate-100 border border-[#e4e7ec] font-mono text-[10px] text-slate-600">
                SKILL.md
              </span>
            </label>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  setLibraryTab("skills");
                  setLibraryOpen(true);
                }}
                className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1"
              >
                <BookOpen className="w-3 h-3" />
                Browse Skill Templates
              </button>
              <span className="text-[11px] font-mono text-slate-400">
                {chatSkillMd.length} / 10000
              </span>
            </div>
          </div>
          <textarea
            rows={6}
            maxLength={10000}
            value={chatSkillMd}
            onChange={(e) => setChatSkillMd(e.target.value)}
            placeholder={`# Assistant Skill Guidelines\n\n## Allowed Help\n- Discuss architecture trade-offs and debugging strategies\n- Explain standard library APIs and test patterns\n\n## Boundaries\n- Never write complete patches or reveal exact bug fixes`}
            className="saas-input w-full px-3.5 py-3 rounded-xl text-xs font-mono leading-relaxed"
          />
          <p className="text-[11px] text-slate-400 mt-1">
            Optional structured Markdown skill file injected privately into the candidate AI
            assistant.
          </p>
        </div>
      </section>

      {/* Section 4: Problem Statement & Assessment Guidelines */}
      <section className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
        <div className="pb-4 border-b border-[#f2f4f7]">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
            Step 4 · Candidate Brief
          </div>
          <h2 className="text-base font-semibold text-slate-900 mt-0.5 flex items-center gap-2">
            <FileText className="w-4 h-4 text-slate-500" />
            Problem Statement &amp; Assessment Guidelines
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Both fields support full Markdown formatting and are displayed directly in the candidate
            workspace.
          </p>
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label className="text-xs font-semibold text-slate-900">Problem Statement</label>
            <span className="text-[11px] font-mono text-slate-400">
              {problemStatementMd.length} / 10000
            </span>
          </div>
          <p className="text-xs text-slate-500">
            Describe the problem in clear product or engineering terms — or leave blank to draft
            and refine it with the Workspace Agent inside Workspace Studio.
          </p>
          <textarea
            rows={6}
            maxLength={10000}
            value={problemStatementMd}
            onChange={(e) => setProblemStatementMd(e.target.value)}
            placeholder={`## Context\nDescribe what users or systems are experiencing in production...\n\n## What You Need to Deliver\n- Investigate the reported behavior and identify the root cause\n- Implement a reliable fix and verify with unit tests`}
            className="saas-input w-full px-3.5 py-3 rounded-lg text-[13px] leading-relaxed"
          />
        </div>

        <div className="space-y-2 pt-2 border-t border-[#f2f4f7]">
          <div className="flex items-center justify-between gap-2">
            <label className="text-xs font-semibold text-slate-900">Assessment Guidelines</label>
            <span className="text-[11px] font-mono text-slate-400">
              {assessmentGuidelinesMd.length} / 10000
            </span>
          </div>
          <p className="text-xs text-slate-500">
            Share expectations, evaluation focus areas, and workspace guidelines for candidates.
          </p>
          <textarea
            rows={5}
            maxLength={10000}
            value={assessmentGuidelinesMd}
            onChange={(e) => setAssessmentGuidelinesMd(e.target.value)}
            placeholder={`## Guidelines\n- Start by exploring the codebase and running the existing test suite\n- Keep your solution clean, modular, and well-tested\n- Document key findings or trade-offs in Engineering Notes`}
            className="saas-input w-full px-3.5 py-3 rounded-lg text-[13px] leading-relaxed"
          />
        </div>
      </section>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex flex-wrap items-center justify-between gap-3">
          <span>{error}</span>
          {partialAssessment && (
            <button
              type="button"
              onClick={() => onCreated(partialAssessment)}
              className="px-3.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 shrink-0 transition"
            >
              Open Workspace Studio <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      )}

      <div className="flex items-center justify-end gap-3 pt-1">
        {stageStatus && (
          <span className="text-xs text-slate-500 flex items-center gap-1.5">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-600" />
            {stageStatus}
          </span>
        )}
        <button
          type="submit"
          disabled={loading}
          className="px-6 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-sm font-semibold inline-flex items-center gap-2 transition shadow-sm"
        >
          {loading ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Preparing Workspace Studio...
            </>
          ) : (
            <>
              Create &amp; Open Workspace Studio
              <ArrowRight className="w-4 h-4" />
            </>
          )}
        </button>
      </div>

      <TemplateLibraryModal
        open={libraryOpen}
        initialTab={libraryTab}
        onClose={() => setLibraryOpen(false)}
        onApplyInstructions={(content, name) => {
          setChatInstructions(content);
          setAppliedTemplateBanner(`Applied "${name}" to System Instructions.`);
        }}
        onApplySkillMd={(content, name) => {
          setChatSkillMd(content);
          setAppliedTemplateBanner(`Applied "${name}" to Assistant Skill File (SKILL.md).`);
        }}
        onApplyBundle={(instructions, skillMd, name) => {
          setChatInstructions(instructions);
          setChatSkillMd(skillMd);
          setAppliedTemplateBanner(
            `Applied "${name}" preset to System Instructions and SKILL.md.`
          );
        }}
      />
    </form>
  );
};
