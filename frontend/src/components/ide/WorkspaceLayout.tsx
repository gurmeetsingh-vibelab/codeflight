import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Send,
  Clock,
  FileText,
  BookOpen,
  Files,
  PanelRightOpen,
  GitBranch,
  Sparkles
} from "lucide-react";
import {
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
import { LeftPanelTab, LeftWorkspacePanel } from "./LeftWorkspacePanel";
import { CodeEditor, OpenTab } from "./CodeEditor";
import { BottomConsole, ConsoleTab } from "./BottomConsole";
import { AiStudioPanel } from "./AiStudioPanel";

interface Props {
  session: SessionConfig;
  ticket: IncidentTicket;
  assessmentTitle?: string;
  onSubmitted: () => void;
}

type DragTarget = "left" | "right" | "bottom" | null;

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

  // Right Panel (Standalone AI Chat Assistant)
  const [aiOpen, setAiOpen] = useState(session.ai_harness_enabled);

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
          <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-800 font-mono text-[11px] font-semibold flex items-center gap-1">
            <Clock className="w-3 h-3 text-slate-500" /> {formatTimer(remainingSec)}
          </span>
        </div>

        <button
          type="button"
          onClick={handleSubmit}
          disabled={submitting}
          className="px-3.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white font-semibold text-xs flex items-center gap-1.5 transition"
        >
          <Send className="w-3 h-3" />
          {submitting ? "Submitting..." : "Submit Assessment"}
        </button>
      </header>

      {/* Main 3-Column Stretchable IDE Workbench */}
      <div className="flex-1 flex min-h-0">
        {/* Left Panel: Problem | Instructions | Files (or Left Edge Rail) */}
        {leftOpen ? (
          <>
            <aside
              style={{ width: `${leftWidth}px` }}
              className="bg-white min-h-0 shrink-0 flex flex-col"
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
              className="group relative w-[5px] -mx-[2px] z-10 cursor-col-resize shrink-0 flex items-center justify-center select-none"
            >
              <div
                className={`h-full transition-all duration-150 ${
                  dragging === "left"
                    ? "w-[3px] bg-indigo-500"
                    : "w-px bg-slate-200 group-hover:w-[3px] group-hover:bg-indigo-400/80"
                }`}
              />
            </div>
          </>
        ) : (
          <div className="w-9 bg-slate-50 border-r border-slate-200 flex flex-col items-center py-2 gap-1.5 shrink-0">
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
            <div className="flex-1 min-h-0">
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
              className="group relative h-[5px] -my-[2px] z-10 cursor-row-resize shrink-0 flex items-center justify-center select-none"
            >
              <div
                className={`w-full transition-all duration-150 ${
                  dragging === "bottom"
                    ? "h-[3px] bg-indigo-500"
                    : "h-px bg-slate-200 group-hover:h-[3px] group-hover:bg-indigo-400/80"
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
                ? "h-8 shrink-0 border-t border-slate-200"
                : consoleMaximized
                ? "flex-1 min-h-0"
                : "shrink-0"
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

        {/* Right Panel: Standalone AI Assistant (or Right Edge Rail) */}
        {session.ai_harness_enabled &&
          (aiOpen ? (
            <>
              {/* Interactive Right-Edge Resize Handle (double-click resets to 360px) */}
              <div
                role="separator"
                aria-orientation="vertical"
                title="Drag to resize · Double-click to reset"
                onMouseDown={startResize("right")}
                onDoubleClick={() => setRightWidth(RIGHT_DEFAULT)}
                className="group relative w-[5px] -mx-[2px] z-10 cursor-col-resize shrink-0 flex items-center justify-center select-none"
              >
                <div
                  className={`h-full transition-all duration-150 ${
                    dragging === "right"
                      ? "w-[3px] bg-indigo-500"
                      : "w-px bg-slate-200 group-hover:w-[3px] group-hover:bg-indigo-400/80"
                  }`}
                />
              </div>

              <aside
                style={{ width: `${rightWidth}px` }}
                className="min-h-0 shrink-0 flex flex-col"
              >
                <AiStudioPanel
                  sessionId={session.session_id}
                  initialPromptBudget={session.ai_prompt_budget}
                  onCollapse={() => setAiOpen(false)}
                />
              </aside>
            </>
          ) : (
            <button
              type="button"
              title="Open AI Assistant"
              onClick={() => setAiOpen(true)}
              className="w-9 bg-slate-50 hover:bg-slate-100 border-l border-slate-200 flex flex-col items-center pt-2.5 gap-2 text-slate-500 hover:text-indigo-600 shrink-0 transition"
            >
              <PanelRightOpen className="w-3.5 h-3.5" />
              <Sparkles className="w-3.5 h-3.5" />
            </button>
          ))}
      </div>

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
