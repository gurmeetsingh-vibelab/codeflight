import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Send,
  Clock,
  FileText,
  BookOpen,
  Files,
  PanelRightOpen,
  PanelRightClose,
  GitBranch,
  Sparkles,
  Mic
} from "lucide-react";
import {
  WorkspaceTabHint,
  createFolder,
  deleteFile,
  getDiff,
  listFiles,
  readFile,
  renameFile,
  submitSession,
  writeFile
} from "../../api/client";
import { FileNode, IncidentTicket, SessionConfig } from "../../types/schemas";
import { stopAllVoiceSpeech } from "../../utils/voiceSpeech";
import { LeftPanelTab, LeftWorkspacePanel } from "./LeftWorkspacePanel";
import { CodeEditor, OpenTab } from "./CodeEditor";
import { BottomConsole, ConsoleTab } from "./BottomConsole";
import { AiStudioPanel } from "./AiStudioPanel";
import { ScreenObserverControl } from "./ScreenObserverControl";
import { CodeFlightVoiceIcon } from "./CodeFlightVoiceIcon";
import { VoiceBriefingHost } from "./VoiceBriefingHost";
import { VoiceVivaPanel } from "./VoiceVivaPanel";

interface Props {
  session: SessionConfig;
  ticket: IncidentTicket;
  assessmentTitle?: string;
  onSubmitted: () => void;
}

type DragTarget = "left" | "right" | "bottom" | null;
type RightPanelTab = "assistant" | "voice";

const LEFT_DEFAULT = 340;
const LEFT_MIN = 240;
const LEFT_MAX = 580;

const RIGHT_DEFAULT = 360;
const RIGHT_MIN = 280;
const RIGHT_MAX = 580;

const BOTTOM_DEFAULT = 230;
const BOTTOM_MIN = 120;
const BOTTOM_MAX = 480;

const SOURCE_EXTENSIONS = [
  ".py",
  ".ts",
  ".tsx",
  ".js",
  ".jsx",
  ".go",
  ".rs",
  ".java",
  ".rb",
  ".yaml",
  ".yml",
  ".sh",
  ".tf",
  ".sql",
  ".conf"
];

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

function flattenFilePaths(nodes: FileNode[]): string[] {
  const out: string[] = [];
  for (const n of nodes) {
    if (n.type === "file") out.push(n.path);
    if (n.children) out.push(...flattenFilePaths(n.children));
  }
  return out;
}

function isDotFile(path: string): boolean {
  const base = path.split("/").pop() ?? path;
  return base.startsWith(".");
}

function isTestPath(path: string): boolean {
  const lower = path.toLowerCase();
  const base = lower.split("/").pop() ?? lower;
  return (
    lower.startsWith("tests/") ||
    lower.startsWith("test/") ||
    lower.includes("/tests/") ||
    base.startsWith("test_") ||
    base.endsWith("_test.py") ||
    base.endsWith(".test.ts") ||
    base.endsWith(".spec.ts")
  );
}

function isPrimarySourceFile(path: string): boolean {
  const lower = path.toLowerCase();
  const base = lower.split("/").pop() ?? lower;
  if (isDotFile(path) || isTestPath(path) || base === "__init__.py") return false;
  if (base === "dockerfile" || base.endsWith(".dockerfile")) return true;
  return SOURCE_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function pickPrimaryFile(paths: string[]): string | null {
  if (paths.length === 0) return null;
  return (
    paths.find(isPrimarySourceFile) ??
    paths.find((p) => !isDotFile(p) && !isTestPath(p) && p.toLowerCase() !== "readme.md") ??
    paths.find((p) => !isDotFile(p)) ??
    paths[0]
  );
}

function formatTimer(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export const WorkspaceLayout: React.FC<Props> = ({
  session,
  ticket,
  assessmentTitle,
  onSubmitted
}) => {
  const [files, setFiles] = useState<FileNode[]>([]);
  const [tabs, setTabs] = useState<OpenTab[]>([]);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [showDiff, setShowDiff] = useState(false);
  const [diffText, setDiffText] = useState<string | null>(null);
  const [changedFiles, setChangedFiles] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);

  // Resizable panel dimensions
  const [leftWidth, setLeftWidth] = useState<number>(LEFT_DEFAULT);
  const [rightWidth, setRightWidth] = useState<number>(RIGHT_DEFAULT);
  const [bottomHeight, setBottomHeight] = useState<number>(BOTTOM_DEFAULT);
  const [dragging, setDragging] = useState<DragTarget>(null);

  const tabsRef = useRef<OpenTab[]>([]);
  tabsRef.current = tabs;

  // Left Panel (Problem | Instructions | Files) — defaults to Problem
  const [leftOpen, setLeftOpen] = useState(true);
  const [leftTab, setLeftTab] = useState<LeftPanelTab>("problem");

  // Bottom Panel (Pure Terminal | Notes) — defaults to Terminal
  const [consoleOpen, setConsoleOpen] = useState(true);
  const [consoleMaximized, setConsoleMaximized] = useState(false);
  const [consoleTab, setConsoleTab] = useState<ConsoleTab>("terminal");

  // Right Panel (AI Assistant and/or Voice Viva)
  const hasAiAssistant = Boolean(session.ai_harness_enabled);
  const hasVoiceViva = Boolean(session.voice_viva_enabled);
  const hasRightPanel = hasAiAssistant || hasVoiceViva;
  const hasBothRightTabs = hasAiAssistant && hasVoiceViva;

  const [rightOpen, setRightOpen] = useState<boolean>(hasRightPanel);
  const [rightPanelTab, setRightPanelTab] = useState<RightPanelTab>(
    hasAiAssistant ? "assistant" : "voice"
  );
  const [voiceCounts, setVoiceCounts] = useState<{ answered: number; total: number }>({
    answered: 0,
    total: session.voice_viva_questions?.length ?? 0
  });

  // Agent 1 (Voice Assessment Host / Proctor) opens automatically on fresh exam entry
  const briefingStorageKey = `codeflight_briefing_done_${session.session_id}`;
  const [hostOpen, setHostOpen] = useState<boolean>(() => {
    try {
      return window.sessionStorage.getItem(briefingStorageKey) !== "1";
    } catch {
      return true;
    }
  });

  // Brief 1-2s entry veil so workspace files & Live Voice Host are ALREADY live the moment IDE reveals
  const [filesBootstrapped, setFilesBootstrapped] = useState<boolean>(false);
  const [voiceHostReady, setVoiceHostReady] = useState<boolean>(() => !hostOpen);
  const [entryVeilVisible, setEntryVeilVisible] = useState<boolean>(() => hostOpen);

  useEffect(() => {
    const isFresh = (() => {
      try {
        return window.sessionStorage.getItem(`codeflight_briefing_done_${session.session_id}`) !== "1";
      } catch {
        return true;
      }
    })();
    setRightOpen(hasRightPanel);
    setRightPanelTab(hasAiAssistant ? "assistant" : "voice");
    setVoiceCounts({
      answered: 0,
      total: session.voice_viva_questions?.length ?? 0
    });
    setHostOpen(isFresh);
    setFilesBootstrapped(false);
    setVoiceHostReady(!isFresh);
    setEntryVeilVisible(isFresh);
  }, [session.session_id, hasAiAssistant, hasRightPanel, session.voice_viva_questions?.length]);

  // Dismiss readiness veil immediately when BOTH files + Voice Host are ready (or hard 2.1s max ceiling)
  useEffect(() => {
    if (!entryVeilVisible) return;
    if (filesBootstrapped && voiceHostReady) {
      setEntryVeilVisible(false);
      return;
    }
    const maxCapTimer = window.setTimeout(() => {
      setEntryVeilVisible(false);
    }, 2100);
    return () => window.clearTimeout(maxCapTimer);
  }, [entryVeilVisible, filesBootstrapped, voiceHostReady]);

  const handleVoiceHostReady = useCallback(() => {
    setVoiceHostReady(true);
  }, []);

  const handleBriefingFinished = useCallback(() => {
    try {
      window.sessionStorage.setItem(`codeflight_briefing_done_${session.session_id}`, "1");
    } catch {
      // Ignore storage failures in restricted contexts
    }
  }, [session.session_id]);

  const handleHostOpenWorkspaceTab = useCallback(
    (tab: WorkspaceTabHint) => {
      if (tab === "problem" || tab === "instructions") {
        setLeftTab(tab);
        setLeftOpen(true);
      } else if (tab === "voice" && hasVoiceViva) {
        setRightPanelTab("voice");
        setRightOpen(true);
      }
    },
    [hasVoiceViva]
  );

  // Strict audio exclusivity: Agent 2 (Viva Interviewer) only speaks when its tab is visible AND Agent 1 is closed
  const isVoiceVivaActive =
    !hostOpen && rightOpen && (!hasAiAssistant || rightPanelTab === "voice");

  const handleVoiceCountChange = useCallback((answered: number, total: number) => {
    setVoiceCounts({ answered, total });
  }, []);

  const [remainingSec, setRemainingSec] = useState<number>(
    (session.time_limit_minutes ?? 60) * 60
  );

  useEffect(() => {
    const id = window.setInterval(() => {
      setRemainingSec((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, []);

  const refreshFileTree = useCallback(() => {
    listFiles(session.session_id).then(setFiles).catch(console.error);
  }, [session.session_id]);

  const refreshDiff = useCallback(async () => {
    try {
      const res = await getDiff(session.session_id);
      setDiffText(res.unified_diff);
      setChangedFiles(res.files_changed);
    } catch (err) {
      console.error(err);
    }
  }, [session.session_id]);

  // Initial workspace load + deterministic auto-open of primary source file (StrictMode-safe)
  useEffect(() => {
    let cancelled = false;
    setTabs([]);
    setActivePath(null);

    async function bootstrapWorkspace() {
      try {
        const tree = await listFiles(session.session_id);
        if (cancelled) return;
        setFiles(tree);

        const paths = flattenFilePaths(tree);
        const primary = pickPrimaryFile(paths);
        if (primary) {
          try {
            const res = await readFile(session.session_id, primary);
            if (cancelled) return;
            setTabs((prev) =>
              prev.some((t) => t.path === res.path)
                ? prev
                : [...prev, { path: res.path, content: res.content, dirty: false }]
            );
            setActivePath(res.path);
          } catch (err) {
            console.error("Failed to auto-open primary file:", err);
          }
        }
      } catch (err) {
        console.error("Failed to load workspace file tree:", err);
      } finally {
        if (!cancelled) {
          setFilesBootstrapped(true);
        }
      }
    }

    bootstrapWorkspace();
    refreshDiff();

    return () => {
      cancelled = true;
    };
  }, [session.session_id, refreshDiff]);

  const allFilePaths = useMemo(() => flattenFilePaths(files), [files]);

  const handleOpenFile = useCallback(
    async (path: string) => {
      setShowDiff(false);
      const existing = tabsRef.current.find((t) => t.path === path);
      if (existing) {
        setActivePath(path);
        return;
      }
      const res = await readFile(session.session_id, path);
      setTabs((prev) =>
        prev.some((t) => t.path === res.path)
          ? prev
          : [...prev, { path: res.path, content: res.content, dirty: false }]
      );
      setActivePath(res.path);
    },
    [session.session_id]
  );

  // Interactive smooth mouse-drag split panel resize handler
  const startResize = useCallback(
    (target: Exclude<DragTarget, null>) => (e: React.MouseEvent) => {
      e.preventDefault();
      const startX = e.clientX;
      const startY = e.clientY;
      const startSize =
        target === "left" ? leftWidth : target === "right" ? rightWidth : bottomHeight;

      setDragging(target);

      const onMouseMove = (ev: MouseEvent) => {
        if (target === "left") {
          setLeftWidth(clamp(startSize + (ev.clientX - startX), LEFT_MIN, LEFT_MAX));
        } else if (target === "right") {
          setRightWidth(clamp(startSize - (ev.clientX - startX), RIGHT_MIN, RIGHT_MAX));
        } else {
          setBottomHeight(clamp(startSize - (ev.clientY - startY), BOTTOM_MIN, BOTTOM_MAX));
        }
      };

      const onMouseUp = () => {
        setDragging(null);
        window.removeEventListener("mousemove", onMouseMove);
        window.removeEventListener("mouseup", onMouseUp);
      };

      window.addEventListener("mousemove", onMouseMove);
      window.addEventListener("mouseup", onMouseUp);
    },
    [leftWidth, rightWidth, bottomHeight]
  );

  const handleCreateFile = async (path: string) => {
    await writeFile(session.session_id, path, "");
    refreshFileTree();
    await handleOpenFile(path);
    refreshDiff();
  };

  const handleCreateFolder = async (path: string) => {
    await createFolder(session.session_id, path);
    refreshFileTree();
  };

  const handleRenameFile = async (oldPath: string, newPath: string) => {
    const res = await renameFile(session.session_id, oldPath, newPath);
    const resolvedNewPath = res.new_path || newPath;
    setTabs((prev) =>
      prev.map((t) => {
        if (t.path === oldPath) {
          return { ...t, path: resolvedNewPath };
        }
        if (t.path.startsWith(`${oldPath}/`)) {
          return { ...t, path: `${resolvedNewPath}${t.path.slice(oldPath.length)}` };
        }
        return t;
      })
    );
    setActivePath((prev) => {
      if (prev === oldPath) return resolvedNewPath;
      if (prev && prev.startsWith(`${oldPath}/`)) {
        return `${resolvedNewPath}${prev.slice(oldPath.length)}`;
      }
      return prev;
    });
    refreshFileTree();
    refreshDiff();
  };

  const handleCloseTab = useCallback((path: string) => {
    setTabs((prev) => {
      const next = prev.filter((t) => t.path !== path);
      setActivePath((curr) =>
        curr === path ? (next.length > 0 ? next[next.length - 1].path : null) : curr
      );
      return next;
    });
  }, []);

  const handleDeleteFile = async (path: string) => {
    await deleteFile(session.session_id, path);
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
    refreshFileTree();
    refreshDiff();
  };

  const handleChangeContent = (path: string, value: string) => {
    setTabs((prev) =>
      prev.map((t) => (t.path === path ? { ...t, content: value, dirty: true } : t))
    );
  };

  const handleSave = useCallback(
    async (path: string) => {
      const target = tabsRef.current.find((t) => t.path === path);
      if (!target) return;
      await writeFile(session.session_id, target.path, target.content);
      setTabs((prev) => prev.map((t) => (t.path === path ? { ...t, dirty: false } : t)));
      refreshDiff();
    },
    [refreshDiff, session.session_id]
  );

  const handleToggleDiff = async () => {
    if (!showDiff) {
      await refreshDiff();
    }
    setShowDiff((v) => !v);
  };

  const handleSubmit = async () => {
    setHostOpen(false);
    stopAllVoiceSpeech();
    setSubmitting(true);
    try {
      for (const tab of tabsRef.current) {
        if (tab.dirty) {
          await writeFile(session.session_id, tab.path, tab.content);
        }
      }
      await submitSession(session.session_id);
      onSubmitted();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="h-screen flex flex-col bg-[#f7f8fa] text-slate-900 overflow-hidden">
      {/* Full-viewport overlay during active drag so Monaco/xterm never steal mouse events */}
      {dragging && (
        <div
          className={`fixed inset-0 z-50 select-none ${
            dragging === "bottom" ? "cursor-row-resize" : "cursor-col-resize"
          }`}
        />
      )}

      {/* Clean 40px Top Bar */}
      <header className="h-10 px-3 bg-white border-b border-slate-200 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2.5 text-xs min-w-0">
          <div className="w-6 h-6 rounded-md bg-slate-900 text-white font-bold flex items-center justify-center text-[10px] shrink-0">
            CF
          </div>
          <span className="font-semibold text-slate-900 truncate max-w-[360px]">
            {assessmentTitle || "Engineering Assessment"}
          </span>
          <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 uppercase font-mono text-[10px] font-semibold">
            {session.role_track}
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-800 font-mono text-[11px] font-semibold flex items-center gap-1 shrink-0">
            <Clock className="w-3 h-3 text-slate-500" /> {formatTimer(remainingSec)}
          </span>
          {session.screen_observer_enabled && (
            <ScreenObserverControl
              sessionId={session.session_id}
              enabled={Boolean(session.screen_observer_enabled)}
              intervalSeconds={session.screen_capture_interval_seconds}
              activeFile={activePath}
              stopped={submitting}
            />
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => {
              if (hostOpen) {
                handleBriefingFinished();
                setHostOpen(false);
              } else {
                setHostOpen(true);
              }
            }}
            title={
              hostOpen
                ? "Stop CodeFlight Live Voice Host"
                : "Open CodeFlight Live Voice Host to ask anything about rules or format"
            }
            className={`px-2.5 py-1 rounded-full border text-xs font-semibold flex items-center gap-1.5 transition ${
              hostOpen
                ? "bg-slate-900 border-indigo-500/60 text-white shadow-xs"
                : "bg-white hover:bg-slate-50 border-slate-200 text-slate-700"
            }`}
          >
            <CodeFlightVoiceIcon className="w-4 h-4 shrink-0" />
            <span>{hostOpen ? "Voice Live" : "Voice Host"}</span>
            {hostOpen && (
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            )}
          </button>

          <button
            type="button"
            onClick={handleSubmit}
            disabled={submitting}
            className="px-3.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white font-semibold text-xs flex items-center gap-1.5 transition"
          >
            <Send className="w-3 h-3" />
            {submitting ? "Submitting..." : "Submit Assessment"}
          </button>
        </div>
      </header>

      {/* Main 3-Column Stretchable IDE Workbench (Floating Rounded Panes) */}
      <div className="flex-1 flex min-h-0 p-2 bg-[#f4f6f9]">
        {/* Left Panel: Problem | Instructions | Files (or Left Edge Rail) */}
        {leftOpen ? (
          <>
            <aside
              style={{ width: `${leftWidth}px` }}
              className="studio-pane min-h-0 shrink-0 flex flex-col"
            >
              <LeftWorkspacePanel
                session={session}
                ticket={ticket}
                files={files}
                activePath={activePath}
                changedFiles={changedFiles}
                activeTab={leftTab}
                onTabChange={setLeftTab}
                onSelectFile={handleOpenFile}
                onCreateFile={handleCreateFile}
                onCreateFolder={handleCreateFolder}
                onRenameFile={handleRenameFile}
                onDeleteFile={handleDeleteFile}
                onRefreshFiles={refreshFileTree}
                onOpenDiff={() => {
                  setShowDiff(true);
                  refreshDiff();
                }}
                onCollapse={() => setLeftOpen(false)}
              />
            </aside>

            {/* Interactive Left-Edge Resize Handle (double-click resets to 340px) */}
            <div
              role="separator"
              aria-orientation="vertical"
              title="Drag to resize · Double-click to reset"
              onMouseDown={startResize("left")}
              onDoubleClick={() => setLeftWidth(LEFT_DEFAULT)}
              className="group relative w-2 z-10 cursor-col-resize shrink-0 flex items-center justify-center select-none"
            >
              <div
                className={`h-16 rounded-full transition-all duration-150 ${
                  dragging === "left"
                    ? "w-[3px] h-full bg-indigo-500"
                    : "w-[2px] bg-transparent group-hover:w-[3px] group-hover:h-28 group-hover:bg-indigo-400/80"
                }`}
              />
            </div>
          </>
        ) : (
          <div className="w-10 mr-2 studio-pane flex flex-col items-center py-2.5 gap-1.5 shrink-0">
            <button
              type="button"
              title="Open Problem Statement"
              onClick={() => {
                setLeftTab("problem");
                setLeftOpen(true);
              }}
              className="p-1.5 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 transition"
            >
              <FileText className="w-4 h-4" />
            </button>
            <button
              type="button"
              title="Open Assessment Instructions"
              onClick={() => {
                setLeftTab("instructions");
                setLeftOpen(true);
              }}
              className="p-1.5 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 transition"
            >
              <BookOpen className="w-4 h-4" />
            </button>
            <button
              type="button"
              title="Open Project Files"
              onClick={() => {
                setLeftTab("files");
                setLeftOpen(true);
              }}
              className="p-1.5 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 transition"
            >
              <Files className="w-4 h-4" />
            </button>
          </div>
        )}

        {/* Center: Multi-Tab Code Editor + Resizable Bottom Terminal/Notes */}
        <main className="flex-1 flex flex-col min-w-0 min-h-0">
          {!(consoleOpen && consoleMaximized) && (
            <div className="flex-1 min-h-0 studio-pane">
              <CodeEditor
                tabs={tabs}
                activePath={activePath}
                allFiles={allFilePaths}
                diffText={diffText}
                showDiff={showDiff}
                onSelectTab={(p) => {
                  setActivePath(p);
                  setShowDiff(false);
                }}
                onCloseTab={handleCloseTab}
                onChangeContent={handleChangeContent}
                onSave={handleSave}
                onToggleDiff={handleToggleDiff}
                onQuickOpen={handleOpenFile}
              />
            </div>
          )}

          {/* Interactive Bottom-Panel Resize Handle (double-click resets to 230px) */}
          {consoleOpen && !consoleMaximized && (
            <div
              role="separator"
              aria-orientation="horizontal"
              title="Drag to resize · Double-click to reset"
              onMouseDown={startResize("bottom")}
              onDoubleClick={() => setBottomHeight(BOTTOM_DEFAULT)}
              className="group relative h-2 z-10 cursor-row-resize shrink-0 flex items-center justify-center select-none"
            >
              <div
                className={`w-16 rounded-full transition-all duration-150 ${
                  dragging === "bottom"
                    ? "h-[3px] w-full bg-indigo-500"
                    : "h-[2px] bg-transparent group-hover:h-[3px] group-hover:w-28 group-hover:bg-indigo-400/80"
                }`}
              />
            </div>
          )}

          <div
            style={
              consoleOpen && !consoleMaximized
                ? { height: `${bottomHeight}px` }
                : undefined
            }
            className={
              !consoleOpen
                ? "h-9 mt-2 shrink-0 studio-pane"
                : consoleMaximized
                ? "flex-1 min-h-0 studio-pane"
                : "shrink-0 studio-pane"
            }
          >
            <BottomConsole
              sessionId={session.session_id}
              activePath={activePath}
              open={consoleOpen}
              maximized={consoleMaximized}
              activeTab={consoleTab}
              onTabChange={setConsoleTab}
              onToggleOpen={() => {
                setConsoleOpen((v) => !v);
                if (consoleOpen) setConsoleMaximized(false);
              }}
              onToggleMaximize={() => setConsoleMaximized((v) => !v)}
            />
          </div>
        </main>

        {/* Right Panel: AI Assistant and/or Voice Viva (or Right Edge Rail) */}
        {hasRightPanel &&
          (rightOpen ? (
            <>
              {/* Interactive Right-Edge Resize Handle (double-click resets to 360px) */}
              <div
                role="separator"
                aria-orientation="vertical"
                title="Drag to resize · Double-click to reset"
                onMouseDown={startResize("right")}
                onDoubleClick={() => setRightWidth(RIGHT_DEFAULT)}
                className="group relative w-2 z-10 cursor-col-resize shrink-0 flex items-center justify-center select-none"
              >
                <div
                  className={`h-16 rounded-full transition-all duration-150 ${
                    dragging === "right"
                      ? "w-[3px] h-full bg-indigo-500"
                      : "w-[2px] bg-transparent group-hover:w-[3px] group-hover:h-28 group-hover:bg-indigo-400/80"
                  }`}
                />
              </div>

              <aside
                style={{ width: `${rightWidth}px` }}
                className="studio-pane min-h-0 shrink-0 flex flex-col"
              >
                {hasBothRightTabs ? (
                  <>
                    <div className="h-9 px-2 bg-slate-50/80 border-b border-slate-200 flex items-center justify-between gap-1 shrink-0 select-none">
                      <div className="flex items-center gap-0.5 h-full min-w-0">
                        <button
                          type="button"
                          onClick={() => setRightPanelTab("assistant")}
                          className={`h-full px-2 flex items-center gap-1 border-b-2 text-[11px] transition shrink-0 ${
                            rightPanelTab === "assistant"
                              ? "border-slate-900 text-slate-900 font-semibold"
                              : "border-transparent text-slate-500 hover:text-slate-900"
                          }`}
                        >
                          <Sparkles className="w-3 h-3 text-indigo-600" />
                          <span>AI Assistant</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setRightPanelTab("voice")}
                          className={`h-full px-2 flex items-center gap-1 border-b-2 text-[11px] transition shrink-0 ${
                            rightPanelTab === "voice"
                              ? "border-slate-900 text-slate-900 font-semibold"
                              : "border-transparent text-slate-500 hover:text-slate-900"
                          }`}
                        >
                          <Mic className="w-3 h-3 text-indigo-600" />
                          <span>
                            Voice Viva
                            {voiceCounts.total > 0
                              ? ` (${voiceCounts.answered}/${voiceCounts.total})`
                              : ""}
                          </span>
                        </button>
                      </div>

                      <button
                        type="button"
                        title="Collapse Right Panel"
                        onClick={() => setRightOpen(false)}
                        className="p-1 rounded-md hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition shrink-0"
                      >
                        <PanelRightClose className="w-3.5 h-3.5" />
                      </button>
                    </div>

                    <div
                      className={
                        rightPanelTab === "assistant"
                          ? "flex-1 min-h-0 flex flex-col"
                          : "hidden"
                      }
                    >
                      <AiStudioPanel
                        sessionId={session.session_id}
                        initialPromptBudget={session.ai_prompt_budget}
                        onCollapse={() => setRightOpen(false)}
                      />
                    </div>

                    <div
                      className={
                        rightPanelTab === "voice" ? "flex-1 min-h-0 flex flex-col" : "hidden"
                      }
                    >
                      <VoiceVivaPanel
                        sessionId={session.session_id}
                        activeFile={activePath}
                        isActiveTab={isVoiceVivaActive}
                        candidateName={session.candidate_name}
                        onAnsweredCountChange={handleVoiceCountChange}
                      />
                    </div>
                  </>
                ) : hasAiAssistant ? (
                  <AiStudioPanel
                    sessionId={session.session_id}
                    initialPromptBudget={session.ai_prompt_budget}
                    onCollapse={() => setRightOpen(false)}
                  />
                ) : (
                  <VoiceVivaPanel
                    sessionId={session.session_id}
                    activeFile={activePath}
                    isActiveTab={isVoiceVivaActive}
                    candidateName={session.candidate_name}
                    onAnsweredCountChange={handleVoiceCountChange}
                    onCollapse={() => setRightOpen(false)}
                  />
                )}
              </aside>
            </>
          ) : hasVoiceViva ? (
            <div className="w-10 ml-2 studio-pane flex flex-col items-center py-2.5 gap-1.5 shrink-0">
              <button
                type="button"
                title="Open Right Panel"
                onClick={() => setRightOpen(true)}
                className="p-1.5 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 transition"
              >
                <PanelRightOpen className="w-3.5 h-3.5" />
              </button>
              {hasAiAssistant && (
                <button
                  type="button"
                  title="Open AI Assistant"
                  onClick={() => {
                    setRightPanelTab("assistant");
                    setRightOpen(true);
                  }}
                  className="p-1.5 rounded-md text-slate-500 hover:text-indigo-600 hover:bg-slate-200/70 transition"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                </button>
              )}
              <button
                type="button"
                title={
                  voiceCounts.total > 0
                    ? `Open Voice Viva (${voiceCounts.answered}/${voiceCounts.total})`
                    : "Open Voice Viva"
                }
                onClick={() => {
                  setRightPanelTab("voice");
                  setRightOpen(true);
                }}
                className="p-1.5 rounded-md text-slate-500 hover:text-indigo-600 hover:bg-slate-200/70 flex flex-col items-center gap-0.5 transition"
              >
                <Mic className="w-3.5 h-3.5" />
                {voiceCounts.total > 0 && (
                  <span className="font-mono text-[9px] font-semibold text-slate-500">
                    {voiceCounts.answered}/{voiceCounts.total}
                  </span>
                )}
              </button>
            </div>
          ) : (
            <button
              type="button"
              title="Open AI Assistant"
              onClick={() => setRightOpen(true)}
              className="w-10 ml-2 studio-pane hover:bg-slate-50 flex flex-col items-center pt-2.5 gap-2 text-slate-500 hover:text-indigo-600 shrink-0 transition"
            >
              <PanelRightOpen className="w-3.5 h-3.5" />
              <Sparkles className="w-3.5 h-3.5" />
            </button>
          ))}
      </div>

      {/* Brief 1-2s Live Exam Readiness Transition (lifts the exact moment Voice Host + IDE are live!) */}
      {entryVeilVisible && (
        <div className="fixed inset-0 z-40 bg-slate-950/88 backdrop-blur-md flex flex-col items-center justify-center p-6 text-white select-none">
          <div className="w-full max-w-sm rounded-3xl bg-slate-900/90 border border-white/10 p-7 text-center space-y-5 shadow-2xl">
            <div className="relative w-14 h-14 mx-auto rounded-2xl bg-gradient-to-br from-slate-800 via-slate-900 to-indigo-950 border border-white/20 flex items-center justify-center">
              <span className="absolute inset-0 rounded-2xl cf-orb-ring bg-indigo-500/35 pointer-events-none" />
              <CodeFlightVoiceIcon className="relative w-8 h-8" />
            </div>

            <div className="space-y-1.5">
              <h2 className="text-base font-semibold tracking-tight text-white">
                Preparing Your Live Exam Session
              </h2>
              <p className="text-xs text-slate-400">
                Connecting isolated cloud sandbox &amp; live CodeFlight Voice Proctor...
              </p>
            </div>

            <div className="space-y-2 text-left text-[11.5px] bg-white/[0.03] border border-white/10 rounded-xl px-3.5 py-3">
              <div className="flex items-center justify-between text-slate-300">
                <span>Workspace repository &amp; terminal</span>
                <span className={filesBootstrapped ? "text-emerald-400 font-semibold" : "text-indigo-300"}>
                  {filesBootstrapped ? "Ready" : "Loading..."}
                </span>
              </div>
              <div className="flex items-center justify-between text-slate-300">
                <span>Live Voice Exam Host</span>
                <span className={voiceHostReady ? "text-emerald-400 font-semibold" : "text-indigo-300"}>
                  {voiceHostReady ? "Connected" : "Connecting..."}
                </span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Agent 1: Real-Time CodeFlight Live Voice Proctor */}
      <VoiceBriefingHost
        session={session}
        assessmentTitle={assessmentTitle}
        open={hostOpen}
        onClose={() => setHostOpen(false)}
        onOpenWorkspaceTab={handleHostOpenWorkspaceTab}
        onBriefingFinished={handleBriefingFinished}
        onReady={handleVoiceHostReady}
      />

      {/* Slim 22px Status Bar */}
      <footer className="h-[22px] px-3 bg-slate-900 text-slate-300 text-[10px] flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <span className="flex items-center gap-1 font-mono">
            <GitBranch className="w-3 h-3" /> incident-active
          </span>
          <span>{changedFiles.length} modified</span>
        </div>
        <span className="text-slate-400">
          Isolated Sandbox
          {session.sandbox_gemini_api_enabled ? " · API Key Available" : ""}
        </span>
      </footer>
    </div>
  );
};
