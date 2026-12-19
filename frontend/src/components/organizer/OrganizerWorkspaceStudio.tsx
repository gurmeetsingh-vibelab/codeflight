import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  Brain,
  Check,
  CheckCircle2,
  Copy,
  FileArchive,
  FileCode2,
  FilePlus,
  FolderUp,
  GitCompare,
  Link2,
  Loader2,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  Play,
  RefreshCw,
  Save,
  Sparkles,
  Terminal,
  Trash2,
  X
} from "lucide-react";
import {
  AssessmentDossier,
  clearAssessmentStage,
  createAssessmentWorkspaceFolder,
  deleteAssessmentWorkspaceFile,
  getAssessmentStagePreview,
  initAssessmentStage,
  listAssessmentWorkspaceFiles,
  OrganizerAgentChatResponse,
  prepareProjectUploadFiles,
  readAssessmentWorkspaceFile,
  uploadAssessmentStage,
  writeAssessmentWorkspaceFile
} from "../../api/organizerApi";
import { AssessmentItem } from "../../types/organizer";
import { FileNode, GroundTruthIncident, IncidentTicket } from "../../types/schemas";
import { VsCodeFileTree } from "../ide/VsCodeFileTree";
import { detectMonacoLanguage } from "../../utils/languageDetect";
import { DiffViewerPanel } from "./DiffViewerPanel";
import { ConfirmDeleteModal } from "./LifecycleModals";
import { OrganizerTerminalPane } from "./OrganizerTerminalPane";
import { RightPanelTab, WorkspaceAgentPanel } from "./WorkspaceAgentPanel";

interface Props {
  assessment: AssessmentItem;
  onBack: () => void;
  onPreviewCandidate: (inviteCode: string) => void;
  onAssessmentUpdated: (updated: AssessmentItem) => void;
}

interface StudioTab {
  path: string;
  content: string;
  dirty: boolean;
}

function detectLanguage(path: string | null): string {
  return detectMonacoLanguage(path);
}

function flattenFilePaths(nodes: FileNode[]): string[] {
  const out: string[] = [];
  for (const n of nodes) {
    if (n.type === "file") out.push(n.path);
    if (n.children) out.push(...flattenFilePaths(n.children));
  }
  return out;
}

function isPreviewableTextPath(path: string): boolean {
  const low = path.replace(/\\/g, "/").toLowerCase();
  return (
    !low.includes("__pycache__/") &&
    !low.includes(".pytest_cache/") &&
    !low.endsWith(".pyc") &&
    !low.endsWith(".pyo") &&
    !low.endsWith(".pyd")
  );
}

function pickInitialFile(paths: string[]): string | null {
  const safePaths = paths.filter(isPreviewableTextPath);
  if (safePaths.length === 0) return null;
  const preferred = safePaths.find((p) => {
    const lower = p.toLowerCase();
    const base = lower.split("/").pop() ?? lower;
    if (base.startsWith(".") || base === "__init__.py" || base === "readme.md") return false;
    return (
      lower.endsWith(".py") ||
      lower.endsWith(".ts") ||
      lower.endsWith(".tsx") ||
      lower.endsWith(".js") ||
      lower.endsWith(".go") ||
      lower.endsWith(".cpp") ||
      lower.endsWith(".hpp") ||
      lower.endsWith(".yaml") ||
      lower.endsWith(".yml") ||
      base === "dockerfile"
    );
  });
  return preferred ?? safePaths.find((p) => !p.startsWith(".")) ?? safePaths[0];
}

export const OrganizerWorkspaceStudio: React.FC<Props> = ({
  assessment,
  onBack,
  onPreviewCandidate,
  onAssessmentUpdated
}) => {
  const [files, setFiles] = useState<FileNode[]>([]);
  const [tabs, setTabs] = useState<StudioTab[]>([]);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [showDiff, setShowDiff] = useState(false);

  const [stagedReady, setStagedReady] = useState<boolean>(Boolean(assessment.staged_ready));
  const [scenarioInjected, setScenarioInjected] = useState<boolean>(
    Boolean(assessment.scenario_injected)
  );
  const [incidentDiff, setIncidentDiff] = useState<string>("");
  const [filesChanged, setFilesChanged] = useState<string[]>([]);
  const [groundTruth, setGroundTruth] = useState<GroundTruthIncident | null>(null);
  const [incidentTicket, setIncidentTicket] = useState<IncidentTicket | null>(null);
  const [dossier, setDossier] = useState<AssessmentDossier | null>(null);
  const [problemStatementMd, setProblemStatementMd] = useState<string>(
    assessment.problem_statement_md ?? ""
  );

  // Toggleable & resizable sidebars
  const [leftOpen, setLeftOpen] = useState<boolean>(true);
  const [rightOpen, setRightOpen] = useState<boolean>(true);
  const [requestedRightTab, setRequestedRightTab] = useState<{
    tab: RightPanelTab;
    nonce: number;
  } | null>(null);
  const [workspaceSyncNonce, setWorkspaceSyncNonce] = useState(0);
  const [repoResetNonce, setRepoResetNonce] = useState(0);
  const [leftWidth, setLeftWidth] = useState<number>(264);
  const [rightWidth, setRightWidth] = useState<number>(420);
  const [terminalOpen, setTerminalOpen] = useState<boolean>(false);
  const [terminalHeight, setTerminalHeight] = useState<number>(220);
  const [draggingPanel, setDraggingPanel] = useState<"left" | "right" | "terminal" | null>(null);

  const [loadingWorkspace, setLoadingWorkspace] = useState<boolean>(true);
  const [stagingAction, setStagingAction] = useState<string | null>(null);
  const [savingPath, setSavingPath] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [copiedCode, setCopiedCode] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const [showClearConfirm, setShowClearConfirm] = useState(false);
  const [clearingStage, setClearingStage] = useState(false);
  const [clearError, setClearError] = useState<string | null>(null);
  const [externalCreateTrigger, setExternalCreateTrigger] = useState<{
    kind: "file" | "folder";
    defaultValue?: string;
    nonce: number;
  } | null>(null);

  const tabsRef = useRef<StudioTab[]>([]);
  tabsRef.current = tabs;

  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const zipInputRef = useRef<HTMLInputElement | null>(null);
  const centerPaneRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const input = folderInputRef.current;
    if (input) {
      input.setAttribute("webkitdirectory", "");
      input.setAttribute("directory", "");
    }
  }, []);

  // Drag-to-resize handlers for Left Explorer, Right Workspace Agent, and Bottom Studio Terminal
  useEffect(() => {
    if (!draggingPanel) return;
    const handleMouseMove = (e: MouseEvent) => {
      if (draggingPanel === "left") {
        setLeftWidth(Math.max(200, Math.min(420, e.clientX)));
      } else if (draggingPanel === "right") {
        setRightWidth(Math.max(320, Math.min(640, window.innerWidth - e.clientX)));
      } else if (draggingPanel === "terminal") {
        const rect = centerPaneRef.current?.getBoundingClientRect();
        if (rect) {
          const maxHeight = Math.max(140, Math.min(440, Math.floor(rect.height - 140)));
          setTerminalHeight(Math.max(140, Math.min(maxHeight, Math.round(rect.bottom - e.clientY))));
        }
      }
    };
    const handleMouseUp = () => setDraggingPanel(null);
    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    document.body.style.userSelect = "none";
    document.body.style.cursor = draggingPanel === "terminal" ? "row-resize" : "col-resize";
    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    };
  }, [draggingPanel]);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((curr) => (curr === msg ? null : curr));
    }, 3200);
  }, []);

  const syncAssessmentFlags = useCallback(
    (nextStaged: boolean, nextInjected: boolean) => {
      setStagedReady(nextStaged);
      setScenarioInjected(nextInjected);
      onAssessmentUpdated({
        ...assessment,
        staged_ready: nextStaged,
        scenario_injected: nextInjected
      });
    },
    [assessment, onAssessmentUpdated]
  );

  const openFile = useCallback(
    async (path: string, forceReload = false) => {
      setShowDiff(false);
      const existing = tabsRef.current.find((t) => t.path === path);
      if (existing && !forceReload) {
        setActivePath(path);
        return;
      }
      try {
        const res = await readAssessmentWorkspaceFile(assessment.assessment_id, path);
        setTabs((prev) => {
          const idx = prev.findIndex((t) => t.path === res.path);
          if (idx >= 0) {
            const copy = [...prev];
            copy[idx] = { path: res.path, content: res.content, dirty: false };
            return copy;
          }
          return [...prev, { path: res.path, content: res.content, dirty: false }];
        });
        setActivePath(res.path);
      } catch (err) {
        setError(err instanceof Error ? err.message : `Failed to read ${path}`);
      }
    },
    [assessment.assessment_id]
  );

  const refreshTreeAndPreview = useCallback(
    async (autoInitIfNeeded = false) => {
      setLoadingWorkspace(true);
      setError(null);
      try {
        let ws = await listAssessmentWorkspaceFiles(assessment.assessment_id);

        if (!ws.staged_ready && autoInitIfNeeded && assessment.repo_source_type !== "UPLOADED_FOLDER") {
          setStagingAction(
            assessment.repo_source_type === "GITHUB_URL"
              ? "Cloning repository baseline..."
              : "Initializing baseline workspace..."
          );
          const initRes = await initAssessmentStage(assessment.assessment_id);
          ws = {
            tree: initRes.tree,
            staged_ready: initRes.staged_ready,
            scenario_injected: false
          };
          setStagingAction(null);
        }

        setFiles(ws.tree);
        syncAssessmentFlags(ws.staged_ready, ws.scenario_injected);

        const preview = await getAssessmentStagePreview(assessment.assessment_id);
        setIncidentDiff(preview.incident_diff || "");
        setFilesChanged(preview.files_changed || []);
        setGroundTruth(preview.ground_truth ?? null);
        setIncidentTicket(preview.incident_ticket ?? null);
        setDossier(preview.dossier ?? null);
        if (preview.staged_ready !== ws.staged_ready || preview.scenario_injected !== ws.scenario_injected) {
          syncAssessmentFlags(preview.staged_ready, preview.scenario_injected);
        }

        const allPaths = flattenFilePaths(ws.tree);
        if (tabsRef.current.length === 0 && allPaths.length > 0) {
          const initial = pickInitialFile(allPaths);
          if (initial) {
            await openFile(initial);
          }
        }
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load Organizer Workspace Studio."
        );
      } finally {
        setLoadingWorkspace(false);
        setStagingAction(null);
      }
    },
    [assessment.assessment_id, assessment.repo_source_type, openFile, syncAssessmentFlags]
  );

  useEffect(() => {
    setTabs([]);
    setActivePath(null);
    setShowDiff(false);
    refreshTreeAndPreview(true).catch(console.error);
  }, [assessment.assessment_id]);

  const allFilePaths = useMemo(() => flattenFilePaths(files), [files]);
  const activeTab = useMemo(
    () => tabs.find((t) => t.path === activePath) ?? null,
    [tabs, activePath]
  );

  const handleSave = useCallback(
    async (path: string) => {
      const target = tabsRef.current.find((t) => t.path === path);
      if (!target) return;
      setSavingPath(path);
      setError(null);
      try {
        await writeAssessmentWorkspaceFile(assessment.assessment_id, target.path, target.content);
        setTabs((prev) => prev.map((t) => (t.path === path ? { ...t, dirty: false } : t)));
        setWorkspaceSyncNonce((n) => n + 1);
        showToast(`Saved ${target.path}`);
      } catch (err) {
        setError(err instanceof Error ? err.message : `Failed to save ${path}`);
      } finally {
        setSavingPath(null);
      }
    },
    [assessment.assessment_id, showToast]
  );

  const refreshStudioWorkspace = useCallback(async () => {
    await refreshTreeAndPreview(false);
    if (tabsRef.current.length > 0) {
      const reloaded = await Promise.all(
        tabsRef.current.map(async (tab) => {
          if (tab.dirty) return tab;
          try {
            const fresh = await readAssessmentWorkspaceFile(assessment.assessment_id, tab.path);
            return { path: fresh.path, content: fresh.content, dirty: false };
          } catch {
            return tab;
          }
        })
      );
      setTabs(reloaded);
    }
    setWorkspaceSyncNonce((n) => n + 1);
    showToast("Workspace files synced.");
  }, [assessment.assessment_id, refreshTreeAndPreview, showToast]);

  // Ctrl+S / Cmd+S to save, Ctrl+` to toggle Studio Terminal
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (activeTab && activeTab.dirty) {
          handleSave(activeTab.path);
        }
        return;
      }
      if (e.ctrlKey && !e.altKey && (e.key === "`" || e.code === "Backquote")) {
        e.preventDefault();
        setTerminalOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeTab, handleSave]);

  const handleRefreshFiles = () => {
    listAssessmentWorkspaceFiles(assessment.assessment_id)
      .then((ws) => {
        setFiles(ws.tree);
        syncAssessmentFlags(ws.staged_ready, ws.scenario_injected);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to refresh tree"));
  };

  const handleCreateFile = async (path: string) => {
    await writeAssessmentWorkspaceFile(assessment.assessment_id, path, "");
    const ws = await listAssessmentWorkspaceFiles(assessment.assessment_id);
    setFiles(ws.tree);
    syncAssessmentFlags(ws.staged_ready, ws.scenario_injected);
    setWorkspaceSyncNonce((n) => n + 1);
    await openFile(path, true);
  };

  const handleCreateFolder = async (path: string) => {
    await createAssessmentWorkspaceFolder(assessment.assessment_id, path);
    const ws = await listAssessmentWorkspaceFiles(assessment.assessment_id);
    setFiles(ws.tree);
    setWorkspaceSyncNonce((n) => n + 1);
  };

  const handleRenameFile = async (oldPath: string, newPath: string) => {
    const existing = await readAssessmentWorkspaceFile(assessment.assessment_id, oldPath);
    await writeAssessmentWorkspaceFile(assessment.assessment_id, newPath, existing.content);
    await deleteAssessmentWorkspaceFile(assessment.assessment_id, oldPath);
    setTabs((prev) =>
      prev.map((t) => (t.path === oldPath ? { ...t, path: newPath } : t))
    );
    setActivePath((curr) => (curr === oldPath ? newPath : curr));
    const ws = await listAssessmentWorkspaceFiles(assessment.assessment_id);
    setFiles(ws.tree);
    setWorkspaceSyncNonce((n) => n + 1);
    showToast(`Renamed ${oldPath} → ${newPath}`);
  };

  const handleDeleteFile = async (path: string) => {
    await deleteAssessmentWorkspaceFile(assessment.assessment_id, path);
    setTabs((prev) => {
      const next = prev.filter((t) => t.path !== path && !t.path.startsWith(`${path}/`));
      setActivePath((curr) =>
        curr && (curr === path || curr.startsWith(`${path}/`))
          ? next.length > 0
            ? next[next.length - 1].path
            : null
          : curr
      );
      return next;
    });
    const ws = await listAssessmentWorkspaceFiles(assessment.assessment_id);
    setFiles(ws.tree);
    setWorkspaceSyncNonce((n) => n + 1);
  };

  const handleCloseTab = (path: string) => {
    setTabs((prev) => {
      const next = prev.filter((t) => t.path !== path);
      setActivePath((curr) =>
        curr === path ? (next.length > 0 ? next[next.length - 1].path : null) : curr
      );
      return next;
    });
  };

  const handleUploadProjectFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const prepared = prepareProjectUploadFiles(fileList);
    if (prepared.length === 0) {
      setError("No valid project files found after filtering .git/node_modules/cache files.");
      return;
    }

    setStagingAction(`Uploading ${prepared.length} file(s)...`);
    setError(null);
    try {
      const res = await uploadAssessmentStage(assessment.assessment_id, prepared);
      setFiles(res.tree);
      setTabs([]);
      setActivePath(null);
      setShowDiff(false);
      setIncidentDiff("");
      setFilesChanged([]);
      setGroundTruth(null);
      setIncidentTicket(null);
      setDossier(null);
      syncAssessmentFlags(res.staged_ready, false);
      setRepoResetNonce((n) => n + 1);

      const paths = flattenFilePaths(res.tree);
      const initial = pickInitialFile(paths);
      if (initial) {
        await openFile(initial, true);
      }
      showToast(`Uploaded ${res.file_count} project file(s) to baseline.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setStagingAction(null);
      if (folderInputRef.current) folderInputRef.current.value = "";
      if (zipInputRef.current) zipInputRef.current.value = "";
    }
  };

  const handleReinitBaseline = async () => {
    setStagingAction(
      assessment.repo_source_type === "GITHUB_URL"
        ? "Re-cloning GitHub repository..."
        : "Re-initializing baseline workspace..."
    );
    setError(null);
    try {
      const res = await initAssessmentStage(assessment.assessment_id);
      setFiles(res.tree);
      setTabs([]);
      setActivePath(null);
      setShowDiff(false);
      setIncidentDiff("");
      setFilesChanged([]);
      setGroundTruth(null);
      setIncidentTicket(null);
      setDossier(null);
      syncAssessmentFlags(res.staged_ready, false);
      setRepoResetNonce((n) => n + 1);

      const paths = flattenFilePaths(res.tree);
      const initial = pickInitialFile(paths);
      if (initial) {
        await openFile(initial, true);
      }
      showToast(
        assessment.repo_source_type === "GITHUB_URL"
          ? "Re-cloned GitHub repository baseline."
          : "Baseline workspace initialized."
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to initialize baseline workspace.");
    } finally {
      setStagingAction(null);
    }
  };

  const handleConfirmClearWorkspace = async () => {
    setClearingStage(true);
    setClearError(null);
    setError(null);
    try {
      await clearAssessmentStage(assessment.assessment_id);
      setFiles([]);
      setTabs([]);
      setActivePath(null);
      setShowDiff(false);
      setIncidentDiff("");
      setFilesChanged([]);
      setGroundTruth(null);
      setIncidentTicket(null);
      setDossier(null);
      syncAssessmentFlags(false, false);
      setRepoResetNonce((n) => n + 1);
      setShowClearConfirm(false);
      showToast("Workspace cleared. Upload a fresh folder or create new files to begin.");
    } catch (err) {
      setClearError(err instanceof Error ? err.message : "Failed to clear workspace.");
    } finally {
      setClearingStage(false);
    }
  };

  const handleAgentAppliedChanges = useCallback(
    async (res: OrganizerAgentChatResponse) => {
      if (res.tree && res.tree.length > 0) {
        setFiles(res.tree);
      } else {
        const ws = await listAssessmentWorkspaceFiles(assessment.assessment_id).catch(() => null);
        if (ws) setFiles(ws.tree);
      }

      if (res.diff_text) {
        setIncidentDiff(res.diff_text);
      }
      const safeChanged = (res.files_changed ?? []).filter(isPreviewableTextPath);
      if (safeChanged.length > 0) {
        setFilesChanged(safeChanged);
      }
      if (res.ground_truth) {
        setGroundTruth(res.ground_truth);
      }
      if (res.ticket) {
        setIncidentTicket(res.ticket);
      }
      if (res.dossier) {
        setDossier(res.dossier);
      }
      if (res.problem_statement_md && res.problem_statement_md.trim()) {
        setProblemStatementMd(res.problem_statement_md.trim());
        onAssessmentUpdated({
          ...assessment,
          staged_ready: res.staged_ready,
          scenario_injected: res.scenario_injected,
          problem_statement_md: res.problem_statement_md.trim()
        });
      } else {
        syncAssessmentFlags(res.staged_ready, res.scenario_injected);
      }

      // Reload open tabs from disk if agent edited them
      if (safeChanged.length > 0) {
        const reloaded = await Promise.all(
          tabsRef.current.map(async (tab) => {
            if (!safeChanged.includes(tab.path)) return tab;
            try {
              const fresh = await readAssessmentWorkspaceFile(assessment.assessment_id, tab.path);
              return { path: fresh.path, content: fresh.content, dirty: false };
            } catch {
              return tab;
            }
          })
        );
        setTabs(reloaded);

        // Open first newly created/edited text code file (never .pyc or __pycache__)
        const firstCodeFile =
          safeChanged.find((p) => !p.endsWith("__init__.py")) ?? safeChanged[0];
        if (firstCodeFile) {
          await openFile(firstCodeFile, true);
        }
        showToast(
          `Workspace Agent updated ${safeChanged.length} file${
            safeChanged.length === 1 ? "" : "s"
          }.`
        );
      }
    },
    [assessment, onAssessmentUpdated, openFile, showToast, syncAssessmentFlags]
  );

  const handleCopyCode = () => {
    navigator.clipboard.writeText(assessment.invite_code);
    setCopiedCode(true);
    window.setTimeout(() => setCopiedCode(false), 1800);
  };

  const handleCopyLink = () => {
    const link = `${window.location.origin}/?invite=${encodeURIComponent(assessment.invite_code)}`;
    navigator.clipboard.writeText(link);
    setCopiedLink(true);
    window.setTimeout(() => setCopiedLink(false), 1800);
  };

  const sourceBadgeLabel =
    assessment.repo_source_type === "GITHUB_URL"
      ? "GitHub Repo"
      : assessment.repo_source_type === "UPLOADED_FOLDER"
      ? "Uploaded Folder"
      : assessment.repo_source_type === "EMPTY_PROJECT"
      ? "Blank Workspace"
      : assessment.repo_source_type;

  return (
    <div className="h-screen flex flex-col bg-[#f8f9fb] text-slate-900 overflow-hidden">
      {/* Hidden inputs for Upload Folder / .zip inside Studio */}
      <input
        ref={folderInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => handleUploadProjectFiles(e.target.files)}
      />
      <input
        ref={zipInputRef}
        type="file"
        accept=".zip,application/zip"
        className="hidden"
        onChange={(e) => handleUploadProjectFiles(e.target.files)}
      />

      {/* Top Studio Header */}
      <header className="h-14 px-4 bg-white border-b border-[#e4e7ec] flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={onBack}
            className="px-2.5 py-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 inline-flex items-center gap-1.5 shrink-0 transition"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to Assessments
          </button>

          <div className="h-5 w-px bg-slate-200 shrink-0" />

          <div className="min-w-0">
            <div className="flex items-center gap-2 min-w-0">
              <h1 className="text-sm font-semibold text-slate-900 truncate">
                {assessment.title}
              </h1>
              <span className="px-1.5 py-0.5 rounded bg-slate-100 uppercase font-mono text-[10px] font-semibold text-slate-700 shrink-0">
                {assessment.role_track}
              </span>
              {assessment.status === "STOPPED" ? (
                <span className="px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-700 text-[10px] font-semibold inline-flex items-center gap-1 shrink-0">
                  <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
                  Stopped
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-semibold inline-flex items-center gap-1 shrink-0">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                  Active
                </span>
              )}
              {scenarioInjected ? (
                <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-semibold inline-flex items-center gap-1 shrink-0">
                  <CheckCircle2 className="w-3 h-3" />
                  Scenario Ready
                </span>
              ) : stagedReady ? (
                <span className="px-2 py-0.5 rounded-full bg-sky-50 border border-sky-200 text-sky-700 text-[10px] font-semibold shrink-0">
                  Files Loaded
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-700 text-[10px] font-semibold shrink-0">
                  Awaiting Files
                </span>
              )}
            </div>
            <div className="text-[11px] text-slate-500 truncate">
              Organizer Workspace Studio · {sourceBadgeLabel}
              {assessment.repo_source_type === "GITHUB_URL" && assessment.repo_source_ref
                ? ` · ${assessment.repo_source_ref}`
                : ""}
            </div>
          </div>
        </div>

        {/* Invite Code + Copy Code / Copy Link + Preview as Candidate */}
        <div className="flex items-center gap-2 shrink-0">
          <div className="hidden sm:flex items-center gap-1 bg-slate-50 border border-[#e4e7ec] rounded-xl px-2.5 py-1">
            <span className="text-[10px] uppercase tracking-wider font-semibold text-slate-400 mr-1">
              Invite
            </span>
            <span className="font-mono text-xs font-bold text-indigo-700 tracking-wide">
              {assessment.invite_code}
            </span>
            <button
              type="button"
              onClick={handleCopyCode}
              title="Copy Invite Code"
              className="ml-1 px-2 py-1 rounded-lg hover:bg-white text-[11px] font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1 transition"
            >
              {copiedCode ? (
                <Check className="w-3 h-3 text-emerald-600" />
              ) : (
                <Copy className="w-3 h-3" />
              )}
              {copiedCode ? "Copied" : "Copy Code"}
            </button>
            <button
              type="button"
              onClick={handleCopyLink}
              title="Copy Direct Candidate Invite Link"
              className="px-2 py-1 rounded-lg hover:bg-white text-[11px] font-medium text-indigo-700 hover:text-indigo-900 inline-flex items-center gap-1 transition"
            >
              {copiedLink ? (
                <Check className="w-3 h-3 text-emerald-600" />
              ) : (
                <Link2 className="w-3 h-3" />
              )}
              {copiedLink ? "Link Copied" : "Copy Link"}
            </button>
          </div>

          <button
            type="button"
            onClick={() => onPreviewCandidate(assessment.invite_code)}
            className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
          >
            <Play className="w-3.5 h-3.5" />
            Preview as Candidate
          </button>
        </div>
      </header>

      {/* Inline Toast / Error Strip */}
      {(toast || error) && (
        <div className="px-4 py-2 border-b border-[#e4e7ec] bg-white flex items-center justify-between gap-3 text-xs shrink-0">
          {error ? (
            <div className="flex items-center gap-2 text-rose-700 font-medium min-w-0">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span className="truncate">{error}</span>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-emerald-700 font-medium min-w-0">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span className="truncate">{toast}</span>
            </div>
          )}
          <button
            type="button"
            onClick={() => {
              setError(null);
              setToast(null);
            }}
            className="p-1 rounded hover:bg-slate-100 text-slate-400 hover:text-slate-700 shrink-0"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* 3-Pane Studio Workbench with Toggleable & Resizable Floating Rounded Panes */}
      <div className="flex-1 flex min-h-0 relative p-2.5 bg-[#f4f6f9]">
        {/* LEFT PANE: Toggleable & Resizable File Explorer */}
        {leftOpen ? (
          <>
            <aside
              style={{ width: `${leftWidth}px` }}
              className="studio-pane flex flex-col min-h-0 shrink-0"
            >
              <div className="px-3 py-2.5 border-b border-[#e4e7ec] bg-slate-50/70 space-y-2 shrink-0">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-[11px] font-semibold text-slate-800 truncate">
                      Workspace Files
                    </span>
                    <span className="text-[10px] font-mono text-slate-400">
                      {allFilePaths.length}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setLeftOpen(false)}
                    title="Hide Files Sidebar"
                    className="p-1 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-200/60 transition"
                  >
                    <PanelLeftClose className="w-3.5 h-3.5" />
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  <button
                    type="button"
                    disabled={Boolean(stagingAction)}
                    onClick={() => folderInputRef.current?.click()}
                    className="px-2 py-1.5 rounded-md bg-white hover:bg-slate-100/80 border border-slate-200/80 disabled:opacity-50 text-xs font-medium text-slate-700 inline-flex items-center justify-center gap-1.5 transition"
                    title="Upload local project folder"
                  >
                    <FolderUp className="w-3.5 h-3.5 text-indigo-600" />
                    Folder
                  </button>
                  <button
                    type="button"
                    disabled={Boolean(stagingAction)}
                    onClick={() => zipInputRef.current?.click()}
                    className="px-2 py-1.5 rounded-md bg-white hover:bg-slate-100/80 border border-slate-200/80 disabled:opacity-50 text-xs font-medium text-slate-700 inline-flex items-center justify-center gap-1.5 transition"
                    title="Upload .zip archive"
                  >
                    <FileArchive className="w-3.5 h-3.5 text-slate-500" />
                    .zip
                  </button>
                  {assessment.repo_source_type !== "UPLOADED_FOLDER" && (
                    <button
                      type="button"
                      disabled={Boolean(stagingAction) || clearingStage}
                      onClick={handleReinitBaseline}
                      className="px-2 py-1.5 rounded-md bg-slate-100/80 hover:bg-slate-200/70 disabled:opacity-50 text-xs font-medium text-slate-600 hover:text-slate-900 inline-flex items-center justify-center gap-1 transition"
                    >
                      <RefreshCw className={`w-3 h-3 ${stagingAction ? "animate-spin" : ""}`} />
                      {assessment.repo_source_type === "GITHUB_URL" ? "Re-clone" : "Reset"}
                    </button>
                  )}
                  {(stagedReady || allFilePaths.length > 0) && (
                    <button
                      type="button"
                      disabled={Boolean(stagingAction) || clearingStage}
                      onClick={() => {
                        setClearError(null);
                        setShowClearConfirm(true);
                      }}
                      className={`${
                        assessment.repo_source_type === "UPLOADED_FOLDER" ? "col-span-2" : ""
                      } px-2 py-1.5 rounded-md bg-rose-50/70 hover:bg-rose-100/80 disabled:opacity-50 text-xs font-medium text-rose-700 inline-flex items-center justify-center gap-1 transition`}
                      title="Remove all loaded files and clear staged scenario"
                    >
                      <Trash2 className="w-3 h-3" />
                      Clear
                    </button>
                  )}
                </div>
                {stagingAction && (
                  <div className="flex items-center gap-1.5 text-[11px] text-indigo-700 bg-indigo-50 border border-indigo-100 rounded-lg px-2 py-1">
                    <Loader2 className="w-3 h-3 animate-spin shrink-0" />
                    <span className="truncate">{stagingAction}</span>
                  </div>
                )}
              </div>

              {loadingWorkspace && files.length === 0 ? (
                <div className="flex-1 flex flex-col items-center justify-center p-6 text-center gap-2 text-xs text-slate-400">
                  <Loader2 className="w-5 h-5 animate-spin text-indigo-500" />
                  <span>Loading workspace tree...</span>
                </div>
              ) : (
                <VsCodeFileTree
                  files={files}
                  activePath={activePath}
                  changedFiles={filesChanged}
                  onSelectFile={(p) => openFile(p)}
                  onCreateFile={handleCreateFile}
                  onCreateFolder={handleCreateFolder}
                  onRenameFile={handleRenameFile}
                  onDeleteFile={handleDeleteFile}
                  onRefreshFiles={handleRefreshFiles}
                  externalCreateTrigger={externalCreateTrigger}
                />
              )}
            </aside>
            {/* Left Drag Resizer */}
            <div
              onMouseDown={() => setDraggingPanel("left")}
              title="Drag to resize files sidebar"
              className="group w-2 cursor-col-resize flex items-center justify-center shrink-0 select-none"
            >
              <div className="w-[2px] h-16 rounded-full bg-transparent group-hover:w-[3px] group-hover:h-28 group-hover:bg-indigo-400/75 transition-all" />
            </div>
          </>
        ) : (
          <div className="w-10 mr-2 studio-pane flex flex-col items-center py-2.5 shrink-0">
            <button
              type="button"
              onClick={() => setLeftOpen(true)}
              title="Show Files Sidebar"
              className="p-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition"
            >
              <PanelLeftOpen className="w-4 h-4" />
            </button>
          </div>
        )}

        {/* CENTER PANE: Monaco Editor + Injected Bug Git Diff Toggle + Resizable Studio Terminal */}
        <div ref={centerPaneRef} className="flex-1 flex flex-col min-w-0 min-h-0">
          <main className="flex-1 flex flex-col min-w-0 min-h-0 studio-pane">
          {/* Tab Bar + Diff Toggle + Save */}
          <div className="h-10 flex items-center justify-between bg-slate-50 border-b border-[#e4e7ec] px-2 shrink-0">
            <div className="flex items-center overflow-x-auto h-full">
              {tabs.map((tab) => {
                const isActive = tab.path === activePath && !showDiff;
                const fileName = tab.path.split("/").pop();
                const isInjectedFile = filesChanged.includes(tab.path);
                return (
                  <div
                    key={tab.path}
                    onClick={() => {
                      setActivePath(tab.path);
                      setShowDiff(false);
                    }}
                    className={`h-full px-3 flex items-center gap-1.5 text-xs cursor-pointer border-r border-slate-200/80 select-none transition ${
                      isActive
                        ? "bg-white text-slate-900 font-semibold border-t-2 border-t-slate-900"
                        : "text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    <FileCode2
                      className={`w-3.5 h-3.5 shrink-0 ${
                        isInjectedFile ? "text-amber-600" : "text-indigo-500"
                      }`}
                    />
                    <span className="truncate max-w-[150px]">{fileName}</span>
                    {tab.dirty && (
                      <span
                        title="Unsaved changes"
                        className="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0"
                      />
                    )}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleCloseTab(tab.path);
                      }}
                      className="p-0.5 rounded hover:bg-slate-200 text-slate-400 hover:text-slate-700"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                );
              })}
            </div>

            <div className="flex items-center gap-1.5 pl-2 shrink-0">
              <button
                type="button"
                onClick={() => setTerminalOpen((v) => !v)}
                title="Toggle Studio Terminal (Ctrl+`)"
                className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold inline-flex items-center gap-1.5 transition ${
                  terminalOpen
                    ? "bg-indigo-50 border-indigo-200 text-indigo-700 hover:bg-indigo-100/70"
                    : "bg-white border-slate-200 text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Terminal className="w-3.5 h-3.5" />
                Terminal
              </button>

              <button
                type="button"
                onClick={() => setShowDiff((v) => !v)}
                className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold inline-flex items-center gap-1.5 transition ${
                  showDiff
                    ? "bg-slate-900 text-white border-slate-900"
                    : scenarioInjected
                    ? "bg-indigo-50 border-indigo-200 text-indigo-700 hover:bg-indigo-100/70"
                    : "bg-white border-slate-200 text-slate-700 hover:bg-slate-100"
                }`}
              >
                <GitCompare className="w-3.5 h-3.5" />
                {showDiff ? "Back to Editor" : "Git Diff"}
                {filesChanged.length > 0 && (
                  <span
                    className={`px-1.5 py-0.2 rounded-full font-mono text-[10px] ${
                      showDiff ? "bg-white/20 text-white" : "bg-indigo-600 text-white"
                    }`}
                  >
                    {filesChanged.length}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => activeTab && handleSave(activeTab.path)}
                disabled={!activeTab || !activeTab.dirty || savingPath === activeTab.path}
                className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-35 text-white text-[11px] font-semibold inline-flex items-center gap-1 transition"
              >
                <Save className="w-3 h-3" />
                {savingPath === activeTab?.path ? "Saving..." : "Save"}
              </button>
            </div>
          </div>

          {/* Breadcrumb Bar */}
          {!showDiff && activeTab && (
            <div className="px-4 py-1.5 bg-white border-b border-slate-100 text-[11px] font-mono text-slate-400 flex items-center justify-between shrink-0">
              <span className="truncate">{activeTab.path.split("/").join("  ›  ")}</span>
              <div className="flex items-center gap-2 shrink-0">
                {filesChanged.includes(activeTab.path) && (
                  <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 text-[10px] font-sans font-medium">
                    Modified by Agent
                  </span>
                )}
                <span className="uppercase text-[10px]">{detectLanguage(activeTab.path)}</span>
              </div>
            </div>
          )}

          {/* Diff Bar */}
          {showDiff && (
            <div className="px-4 py-2 bg-slate-50 border-b border-[#e4e7ec] flex flex-wrap items-center justify-between gap-2 shrink-0">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
                <GitCompare className="w-3.5 h-3.5 text-indigo-600" />
                <span>Workspace Diff</span>
              </div>
              {filesChanged.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  {filesChanged.map((fp) => (
                    <button
                      key={fp}
                      type="button"
                      onClick={() => openFile(fp)}
                      className="px-2 py-0.5 rounded-md bg-white border border-[#e4e7ec] hover:border-indigo-300 text-[11px] font-mono text-slate-700 hover:text-indigo-700 transition"
                    >
                      {fp}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Editor or Visual File-by-File Diff Surface */}
          <div className="flex-1 min-h-0">
            {showDiff ? (
              <DiffViewerPanel
                diffText={incidentDiff}
                fileSummaries={dossier?.modified_files_summary}
                onOpenFile={(fp) => openFile(fp)}
              />
            ) : activeTab ? (
              <Editor
                height="100%"
                theme="vs"
                path={`studio://${assessment.assessment_id}/${activeTab.path}`}
                language={detectLanguage(activeTab.path)}
                value={activeTab.content}
                onChange={(val) =>
                  setTabs((prev) =>
                    prev.map((t) =>
                      t.path === activeTab.path
                        ? { ...t, content: val ?? "", dirty: true }
                        : t
                    )
                  )
                }
                options={{
                  minimap: { enabled: false },
                  fontSize: 13,
                  lineHeight: 20,
                  scrollBeyondLastLine: false,
                  automaticLayout: true,
                  padding: { top: 10 }
                }}
              />
            ) : (
              <div className="h-full flex items-center justify-center bg-[#fafbfc] p-8">
                <div className="max-w-md w-full text-center space-y-5">
                  <div className="space-y-1.5">
                    <h3 className="text-base font-semibold text-slate-900">
                      Workspace Studio
                    </h3>
                    <p className="text-[13px] text-slate-500 leading-relaxed">
                      Upload a project folder, create files, or ask the Workspace Agent on the
                      right to build a scenario and draft the candidate problem statement.
                    </p>
                  </div>

                  {allFilePaths.length > 0 ? (
                    <div className="bg-white border border-[#e4e7ec] rounded-xl p-3 text-left space-y-1 shadow-xs">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-2 pb-1">
                        Quick Open Files
                      </div>
                      {allFilePaths.slice(0, 6).map((f) => (
                        <button
                          key={f}
                          type="button"
                          onClick={() => openFile(f)}
                          className="w-full px-2.5 py-1.5 rounded-lg hover:bg-slate-100 text-xs font-mono text-slate-700 flex items-center gap-2 text-left transition"
                        >
                          <FileCode2 className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                          <span className="truncate">{f}</span>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center justify-center gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          setExternalCreateTrigger({
                            kind: "file",
                            defaultValue: "app.py",
                            nonce: Date.now()
                          })
                        }
                        className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition"
                      >
                        <FilePlus className="w-3.5 h-3.5" /> Create First File
                      </button>
                      <button
                        type="button"
                        onClick={() => folderInputRef.current?.click()}
                        className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold inline-flex items-center gap-1.5 transition"
                      >
                        <FolderUp className="w-3.5 h-3.5 text-indigo-600" /> Upload Project Folder
                      </button>
                    </div>
                  )}

                  <div className="text-[11px] text-slate-400">
                    Shortcuts:{" "}
                    <kbd className="px-1.5 py-0.5 rounded bg-slate-200/70 text-slate-700 font-mono">
                      Ctrl+S
                    </kbd>{" "}
                    to save ·{" "}
                    <kbd className="px-1.5 py-0.5 rounded bg-slate-200/70 text-slate-700 font-mono">
                      Ctrl+`
                    </kbd>{" "}
                    to toggle Studio Terminal
                  </div>
                </div>
              </div>
            )}
          </div>
          </main>

          {terminalOpen && (
            <>
              <div
                onMouseDown={() => setDraggingPanel("terminal")}
                title="Drag to resize Studio Terminal"
                className="group h-2 cursor-row-resize flex items-center justify-center shrink-0 select-none"
              >
                <div className="h-[2px] w-16 rounded-full bg-transparent group-hover:h-[3px] group-hover:w-28 group-hover:bg-indigo-400/75 transition-all" />
              </div>
              <section
                style={{ height: `${terminalHeight}px` }}
                className="studio-pane flex flex-col min-h-0 shrink-0"
              >
                <OrganizerTerminalPane
                  assessmentId={assessment.assessment_id}
                  visible={terminalOpen}
                  onRefreshWorkspace={() => {
                    void refreshStudioWorkspace();
                  }}
                  onClose={() => setTerminalOpen(false)}
                />
              </section>
            </>
          )}
        </div>

        {/* RIGHT PANE: Toggleable & Resizable Workspace Agent */}
        {rightOpen ? (
          <>
            <div
              onMouseDown={() => setDraggingPanel("right")}
              title="Drag to resize Workspace Agent panel"
              className="group w-2 cursor-col-resize flex items-center justify-center shrink-0 select-none"
            >
              <div className="w-[2px] h-16 rounded-full bg-transparent group-hover:w-[3px] group-hover:h-28 group-hover:bg-indigo-400/75 transition-all" />
            </div>
            <aside
              style={{ width: `${rightWidth}px` }}
              className="studio-pane flex flex-col min-h-0 shrink-0"
            >
              <WorkspaceAgentPanel
                assessmentId={assessment.assessment_id}
                hasProjectFiles={allFilePaths.some(
                  (fp) => fp !== "README.md" && fp !== ".gitignore"
                )}
                activeEditorFile={activePath}
                dossier={dossier}
                problemStatementMd={problemStatementMd}
                incidentDiff={incidentDiff}
                filesChanged={filesChanged}
                incidentTicket={incidentTicket}
                groundTruth={groundTruth}
                requestedTab={requestedRightTab}
                workspaceSyncNonce={workspaceSyncNonce}
                repoResetNonce={repoResetNonce}
                onOpenFile={(fp) => openFile(fp)}
                onOpenDiff={() => setShowDiff(true)}
                onAgentAppliedChanges={handleAgentAppliedChanges}
                onProblemStatementSaved={(nextMd) => {
                  setProblemStatementMd(nextMd);
                  onAssessmentUpdated({ ...assessment, problem_statement_md: nextMd });
                  showToast("Candidate problem statement updated.");
                }}
                onCollapse={() => setRightOpen(false)}
              />
            </aside>
          </>
        ) : (
          <div className="w-11 ml-2 studio-pane flex flex-col items-center py-2.5 gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => setRightOpen(true)}
              title="Expand Right Sidebar"
              className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition"
            >
              <PanelRightOpen className="w-4 h-4" />
            </button>
            <div className="w-5 h-px bg-slate-200 my-0.5" />
            <button
              type="button"
              onClick={() => {
                setRequestedRightTab({ tab: "agent", nonce: Date.now() });
                setRightOpen(true);
              }}
              title="Open Agent"
              className="p-1.5 rounded-lg text-indigo-600 hover:bg-indigo-50 transition"
            >
              <Sparkles className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => {
                setRequestedRightTab({ tab: "guide", nonce: Date.now() });
                setRightOpen(true);
              }}
              title="Open Assessment Guide"
              className="relative p-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition"
            >
              <BookOpen className="w-4 h-4" />
              {(scenarioInjected || Boolean(dossier)) && (
                <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-emerald-500" />
              )}
            </button>
            <button
              type="button"
              onClick={() => {
                setRequestedRightTab({ tab: "memory", nonce: Date.now() });
                setRightOpen(true);
              }}
              title="Open Memory & Guardrails"
              className="p-1.5 rounded-lg text-slate-600 hover:text-indigo-700 hover:bg-indigo-50 transition"
            >
              <Brain className="w-4 h-4" />
            </button>
          </div>
        )}
      </div>
      <ConfirmDeleteModal
        open={showClearConfirm}
        title="Clear Workspace Files?"
        description={`Remove all currently loaded files and any injected scenario from "${assessment.title}" so you can upload a fresh folder or start clean.`}
        consequence="Existing candidate submissions are not affected, but any unsaved edits or staged scenario artifacts in this workspace will be permanently deleted."
        confirmLabel="Clear Workspace"
        loading={clearingStage}
        error={clearError}
        onCancel={() => {
          setShowClearConfirm(false);
          setClearError(null);
        }}
        onConfirm={handleConfirmClearWorkspace}
      />
    </div>
  );
};
