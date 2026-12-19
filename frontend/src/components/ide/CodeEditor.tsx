import React, { useEffect } from "react";
import Editor from "@monaco-editor/react";
import { Save, GitCompare, X, FileCode2 } from "lucide-react";

export interface OpenTab {
  path: string;
  content: string;
  dirty: boolean;
}

interface Props {
  tabs: OpenTab[];
  activePath: string | null;
  allFiles: string[];
  diffText: string | null;
  showDiff: boolean;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onChangeContent: (path: string, value: string) => void;
  onSave: (path: string) => void;
  onToggleDiff: () => void;
  onQuickOpen: (path: string) => void;
}

function detectLanguage(path: string | null): string {
  if (!path) return "plaintext";
  if (path.endsWith(".py")) return "python";
  if (path.endsWith(".yaml") || path.endsWith(".yml")) return "yaml";
  if (path.endsWith(".json")) return "json";
  if (path.endsWith(".ts") || path.endsWith(".tsx")) return "typescript";
  if (path.endsWith(".js") || path.endsWith(".jsx")) return "javascript";
  if (path.endsWith(".md")) return "markdown";
  if (path.endsWith(".sh")) return "shell";
  if (path.endsWith(".sql")) return "sql";
  if (path.endsWith(".css")) return "css";
  if (path.endsWith(".html")) return "html";
  if (path.endsWith("Dockerfile")) return "dockerfile";
  if (path.endsWith(".conf")) return "nginx";
  return "plaintext";
}

export const CodeEditor: React.FC<Props> = ({
  tabs,
  activePath,
  allFiles,
  diffText,
  showDiff,
  onSelectTab,
  onCloseTab,
  onChangeContent,
  onSave,
  onToggleDiff,
  onQuickOpen
}) => {
  const activeTab = tabs.find((t) => t.path === activePath) ?? null;

  // Ctrl+S / Cmd+S keyboard save shortcut
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (activeTab && activeTab.dirty) {
          onSave(activeTab.path);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeTab, onSave]);

  return (
    <div className="h-full flex flex-col bg-white">
      {/* Multi-Tab Bar + Actions */}
      <div className="h-9 flex items-center justify-between bg-slate-50 border-b border-slate-200 px-2">
        <div className="flex items-center overflow-x-auto h-full">
          {tabs.map((tab) => {
            const isActive = tab.path === activePath && !showDiff;
            const fileName = tab.path.split("/").pop();
            return (
              <div
                key={tab.path}
                onClick={() => onSelectTab(tab.path)}
                className={`h-full px-3 flex items-center gap-2 text-xs cursor-pointer border-r border-slate-200/80 select-none transition ${
                  isActive
                    ? "bg-white text-slate-900 font-semibold border-t-2 border-t-slate-900"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                <FileCode2 className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                <span className="truncate max-w-[140px]">{fileName}</span>
                {tab.dirty && <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />}
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onCloseTab(tab.path);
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
            onClick={onToggleDiff}
            className={`px-2.5 py-1 rounded-md border text-[11px] font-medium flex items-center gap-1 transition ${
              showDiff
                ? "bg-slate-900 text-white border-slate-900"
                : "bg-white border-slate-200 hover:bg-slate-100 text-slate-700"
            }`}
          >
            <GitCompare className="w-3 h-3" />
            {showDiff ? "Exit Diff" : "Git Diff"}
          </button>
          <button
            onClick={() => activeTab && onSave(activeTab.path)}
            disabled={!activeTab || !activeTab.dirty}
            className="px-2.5 py-1 rounded-md bg-slate-900 hover:bg-slate-800 disabled:opacity-35 text-white text-[11px] font-semibold flex items-center gap-1"
          >
            <Save className="w-3 h-3" /> Save
          </button>
        </div>
      </div>

      {/* Breadcrumb Bar */}
      {activeTab && !showDiff && (
        <div className="px-4 py-1 bg-white border-b border-slate-100 text-[11px] font-mono text-slate-400 flex items-center justify-between">
          <span>{activeTab.path.split("/").join("  ›  ")}</span>
          <span className="uppercase text-[10px]">{detectLanguage(activeTab.path)}</span>
        </div>
      )}

      {/* Editor Surface / Diff / Welcome View */}
      <div className="flex-1 min-h-0">
        {showDiff ? (
          <pre className="h-full overflow-auto p-5 text-xs font-mono text-slate-800 bg-slate-50 whitespace-pre-wrap">
            {diffText || "No working-tree changes yet relative to incident-active."}
          </pre>
        ) : activeTab ? (
          <Editor
            height="100%"
            theme="vs"
            path={activeTab.path}
            language={detectLanguage(activeTab.path)}
            value={activeTab.content}
            onChange={(v) => onChangeContent(activeTab.path, v ?? "")}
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
              <div className="space-y-1">
                <h3 className="text-base font-semibold text-slate-900">Workspace Ready</h3>
                <p className="text-xs text-slate-500">
                  Open a file from the Explorer, review the Task Brief & Notes in the left Activity Bar, or run tests in the Terminal below.
                </p>
              </div>
              {allFiles.length > 0 && (
                <div className="bg-white border border-slate-200 rounded-xl p-3 text-left space-y-1 shadow-sm">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-2 pb-1">
                    Quick Open Files
                  </div>
                  {allFiles.slice(0, 6).map((f) => (
                    <button
                      key={f}
                      onClick={() => onQuickOpen(f)}
                      className="w-full px-2.5 py-1.5 rounded-lg hover:bg-slate-100 text-xs font-mono text-slate-700 flex items-center gap-2 text-left"
                    >
                      <FileCode2 className="w-3.5 h-3.5 text-indigo-500" />
                      {f}
                    </button>
                  ))}
                </div>
              )}
              <div className="text-[11px] text-slate-400">
                Shortcut: <kbd className="px-1.5 py-0.5 rounded bg-slate-200/70 text-slate-700 font-mono">Ctrl+S</kbd> to save active file
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
