import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronRight,
  ChevronDown,
  Folder,
  FolderOpen,
  File,
  FileCode2,
  FileJson,
  FileText,
  FileCog,
  FilePlus,
  FolderPlus,
  Pencil,
  Trash2,
  RefreshCw,
  ChevronsDownUp,
  Check,
  X,
  Box,
  Terminal,
  Database
} from "lucide-react";
import { FileNode } from "../../types/schemas";

interface VsCodeFileTreeProps {
  files: FileNode[];
  activePath: string | null;
  changedFiles: string[];
  onSelectFile: (path: string) => void;
  onCreateFile: (path: string) => Promise<void>;
  onCreateFolder: (path: string) => Promise<void>;
  onRenameFile: (oldPath: string, newPath: string) => Promise<void>;
  onDeleteFile: (path: string) => Promise<void>;
  onRefreshFiles: () => void;
  externalCreateTrigger?: { kind: "file" | "folder"; defaultValue?: string; nonce: number } | null;
}

type InlineCreateState = {
  parentDir: string; // "" for workspace root
  kind: "file" | "folder";
};

const INDENT_STEP = 14;
const BASE_PAD = 8;

function getFileIcon(name: string): React.ReactNode {
  const lower = name.toLowerCase();

  // Dockerfile / Compose
  if (
    lower === "dockerfile" ||
    lower.endsWith(".dockerfile") ||
    lower.startsWith("docker-compose")
  ) {
    return <Box className="w-3.5 h-3.5 text-cyan-600 shrink-0" />;
  }

  // Python
  if (lower.endsWith(".py") || lower.endsWith(".pyi")) {
    return <FileCode2 className="w-3.5 h-3.5 text-blue-600 shrink-0" />;
  }

  // JSON
  if (lower.endsWith(".json") || lower.endsWith(".jsonc")) {
    return <FileJson className="w-3.5 h-3.5 text-amber-600 shrink-0" />;
  }

  // YAML
  if (lower.endsWith(".yaml") || lower.endsWith(".yml")) {
    return <FileCog className="w-3.5 h-3.5 text-purple-600 shrink-0" />;
  }

  // Markdown / Docs
  if (lower.endsWith(".md") || lower.endsWith(".mdx") || lower.endsWith(".txt")) {
    return <FileText className="w-3.5 h-3.5 text-sky-600 shrink-0" />;
  }

  // Shell scripts
  if (lower.endsWith(".sh") || lower.endsWith(".bash") || lower.endsWith(".zsh")) {
    return <Terminal className="w-3.5 h-3.5 text-emerald-600 shrink-0" />;
  }

  // SQL
  if (lower.endsWith(".sql")) {
    return <Database className="w-3.5 h-3.5 text-teal-600 shrink-0" />;
  }

  // TypeScript / JavaScript
  if (
    lower.endsWith(".ts") ||
    lower.endsWith(".tsx") ||
    lower.endsWith(".js") ||
    lower.endsWith(".jsx")
  ) {
    return <FileCode2 className="w-3.5 h-3.5 text-indigo-500 shrink-0" />;
  }

  // Config files
  if (
    lower.endsWith(".toml") ||
    lower.endsWith(".ini") ||
    lower.endsWith(".cfg") ||
    lower.endsWith(".conf") ||
    lower.startsWith(".env") ||
    lower === ".gitignore" ||
    lower === "makefile" ||
    lower === "procfile" ||
    lower.endsWith(".lock")
  ) {
    return <FileCog className="w-3.5 h-3.5 text-slate-500 shrink-0" />;
  }

  return <File className="w-3.5 h-3.5 text-slate-400 shrink-0" />;
}

const IndentGuides: React.FC<{ depth: number }> = ({ depth }) => {
  if (depth <= 0) return null;
  return (
    <>
      {Array.from({ length: depth }).map((_, level) => (
        <span
          key={level}
          aria-hidden="true"
          className="pointer-events-none absolute top-0 bottom-0 w-px bg-slate-200/80 group-hover/tree:bg-slate-300/75"
          style={{ left: `${BASE_PAD + level * INDENT_STEP + 6}px` }}
        />
      ))}
    </>
  );
};

export const VsCodeFileTree: React.FC<VsCodeFileTreeProps> = ({
  files,
  activePath,
  changedFiles,
  onSelectFile,
  onCreateFile,
  onCreateFolder,
  onRenameFile,
  onDeleteFile,
  onRefreshFiles,
  externalCreateTrigger
}) => {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const seenTopLevelRef = useRef<Set<string>>(new Set());

  const [inlineCreate, setInlineCreate] = useState<InlineCreateState | null>(null);
  const [createValue, setCreateValue] = useState("");
  const [renamingPath, setRenamingPath] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [confirmDeletePath, setConfirmDeletePath] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const renameInputRef = useRef<HTMLInputElement | null>(null);

  // Expand all top-level folders by default when they first appear
  useEffect(() => {
    const newlySeenTopDirs: string[] = [];
    for (const node of files) {
      if (node.type === "directory" && !seenTopLevelRef.current.has(node.path)) {
        seenTopLevelRef.current.add(node.path);
        newlySeenTopDirs.push(node.path);
      }
    }
    if (newlySeenTopDirs.length > 0) {
      setExpanded((prev) => {
        const next = new Set(prev);
        for (const p of newlySeenTopDirs) next.add(p);
        return next;
      });
    }
  }, [files]);

  // Support external creation triggers (e.g. Greenfield empty-workspace CTA buttons)
  useEffect(() => {
    if (!externalCreateTrigger) return;
    setActionError(null);
    setRenamingPath(null);
    setConfirmDeletePath(null);
    setInlineCreate({ parentDir: "", kind: externalCreateTrigger.kind });
    setCreateValue(externalCreateTrigger.defaultValue ?? "");
  }, [externalCreateTrigger]);

  // Auto-select filename stem when entering inline rename mode (just like VS Code)
  useEffect(() => {
    if (renamingPath && renameInputRef.current) {
      const input = renameInputRef.current;
      input.focus();
      const dotIdx = renameValue.lastIndexOf(".");
      if (dotIdx > 0) {
        input.setSelectionRange(0, dotIdx);
      } else {
        input.select();
      }
    }
  }, [renamingPath]);

  const changedSet = useMemo(() => new Set(changedFiles), [changedFiles]);

  const modifiedDirSet = useMemo(() => {
    const dirs = new Set<string>();
    for (const f of changedFiles) {
      const parts = f.split("/");
      for (let i = 1; i < parts.length; i++) {
        dirs.add(parts.slice(0, i).join("/"));
      }
    }
    return dirs;
  }, [changedFiles]);

  const toggleFolder = (path: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const handleCollapseAll = () => {
    setExpanded(new Set());
  };

  const handleRefresh = () => {
    setRefreshing(true);
    onRefreshFiles();
    window.setTimeout(() => setRefreshing(false), 450);
  };

  const startCreate = (parentDir: string, kind: "file" | "folder") => {
    setActionError(null);
    setRenamingPath(null);
    setConfirmDeletePath(null);
    if (parentDir) {
      setExpanded((prev) => new Set(prev).add(parentDir));
    }
    setInlineCreate({ parentDir, kind });
    setCreateValue("");
  };

  const commitCreate = async () => {
    if (!inlineCreate) return;
    const raw = createValue.trim().replace(/^\/+/, "");
    if (!raw) {
      setInlineCreate(null);
      return;
    }
    const fullPath = inlineCreate.parentDir ? `${inlineCreate.parentDir}/${raw}` : raw;
    setActionError(null);
    try {
      if (inlineCreate.kind === "file") {
        await onCreateFile(fullPath);
      } else {
        await onCreateFolder(fullPath);
        setExpanded((prev) => new Set(prev).add(fullPath));
      }
      setInlineCreate(null);
      setCreateValue("");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to create item");
    }
  };

  const startRename = (node: FileNode) => {
    setActionError(null);
    setInlineCreate(null);
    setConfirmDeletePath(null);
    setRenamingPath(node.path);
    setRenameValue(node.name);
  };

  const commitRename = async (oldPath: string) => {
    const trimmed = renameValue.trim();
    const parts = oldPath.split("/");
    const oldName = parts[parts.length - 1];
    if (!trimmed || trimmed === oldName) {
      setRenamingPath(null);
      return;
    }
    const parent = parts.slice(0, -1).join("/");
    const newPath = trimmed.includes("/")
      ? trimmed.replace(/^\/+/, "")
      : parent
      ? `${parent}/${trimmed}`
      : trimmed;

    setActionError(null);
    try {
      await onRenameFile(oldPath, newPath);
      setRenamingPath(null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Rename failed");
    }
  };

  const commitDelete = async (path: string) => {
    setActionError(null);
    try {
      await onDeleteFile(path);
      setConfirmDeletePath(null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const renderInlineCreateRow = (depth: number, kind: "file" | "folder") => (
    <div
      className="relative flex items-center gap-1.5 py-1 pr-2 bg-indigo-50/50"
      style={{ paddingLeft: `${BASE_PAD + depth * INDENT_STEP}px` }}
    >
      <IndentGuides depth={depth} />
      {kind === "folder" ? (
        <Folder className="w-3.5 h-3.5 text-amber-500 shrink-0 ml-3.5" />
      ) : (
        <FilePlus className="w-3.5 h-3.5 text-indigo-500 shrink-0 ml-3.5" />
      )}
      <input
        autoFocus
        value={createValue}
        onChange={(e) => setCreateValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commitCreate();
          } else if (e.key === "Escape") {
            setInlineCreate(null);
            setCreateValue("");
          }
        }}
        onBlur={() => {
          if (!createValue.trim()) {
            setInlineCreate(null);
          }
        }}
        placeholder={kind === "file" ? "filename.py" : "folder-name"}
        className="flex-1 min-w-0 px-1.5 py-0.5 rounded border border-indigo-400 bg-white font-mono text-[11px] text-slate-900 focus:outline-none focus:ring-1 focus:ring-indigo-500"
      />
      <button
        type="button"
        title="Confirm"
        onMouseDown={(e) => e.preventDefault()}
        onClick={commitCreate}
        className="p-0.5 rounded text-emerald-600 hover:bg-emerald-50"
      >
        <Check className="w-3 h-3" />
      </button>
      <button
        type="button"
        title="Cancel"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          setInlineCreate(null);
          setCreateValue("");
        }}
        className="p-0.5 rounded text-slate-400 hover:bg-slate-200/70 hover:text-slate-700"
      >
        <X className="w-3 h-3" />
      </button>
    </div>
  );

  const renderNode = (node: FileNode, depth: number): React.ReactNode => {
    if (node.type === "directory") {
      const isExpanded = expanded.has(node.path);
      const hasModifiedChild = modifiedDirSet.has(node.path);
      const isCreatingInside = inlineCreate?.parentDir === node.path;

      return (
        <div key={node.path}>
          <div
            onClick={() => toggleFolder(node.path)}
            className="group relative flex items-center justify-between py-[3.5px] pr-1.5 text-[12px] text-slate-700 hover:bg-slate-100/80 cursor-pointer select-none transition-colors"
            style={{ paddingLeft: `${BASE_PAD + depth * INDENT_STEP}px` }}
          >
            <IndentGuides depth={depth} />
            <div className="flex items-center gap-1 min-w-0 flex-1">
              {isExpanded ? (
                <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              )}
              {isExpanded ? (
                <FolderOpen className="w-3.5 h-3.5 text-amber-500 shrink-0" />
              ) : (
                <Folder className="w-3.5 h-3.5 text-amber-500/90 shrink-0" />
              )}
              <span className="truncate font-medium text-slate-700 ml-0.5">{node.name}</span>
              {hasModifiedChild && !isExpanded && (
                <span
                  title="Contains modified files"
                  className="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0 ml-1"
                />
              )}
            </div>

            {/* Folder Hover Actions: + File, + Folder */}
            <div className="opacity-0 group-hover:opacity-100 flex items-center gap-0.5 shrink-0 transition-opacity">
              <button
                type="button"
                title={`New File in ${node.name}`}
                onClick={(e) => {
                  e.stopPropagation();
                  startCreate(node.path, "file");
                }}
                className="p-0.5 rounded hover:bg-slate-200/90 text-slate-500 hover:text-slate-900"
              >
                <FilePlus className="w-3 h-3" />
              </button>
              <button
                type="button"
                title={`New Folder in ${node.name}`}
                onClick={(e) => {
                  e.stopPropagation();
                  startCreate(node.path, "folder");
                }}
                className="p-0.5 rounded hover:bg-slate-200/90 text-slate-500 hover:text-slate-900"
              >
                <FolderPlus className="w-3 h-3" />
              </button>
            </div>
          </div>

          {isExpanded && (
            <div>
              {isCreatingInside && renderInlineCreateRow(depth + 1, inlineCreate.kind)}
              {node.children?.map((child) => renderNode(child, depth + 1))}
            </div>
          )}
        </div>
      );
    }

    const isActive = node.path === activePath;
    const isModified = changedSet.has(node.path);
    const isRenaming = renamingPath === node.path;
    const isConfirmingDelete = confirmDeletePath === node.path;

    return (
      <div
        key={node.path}
        onClick={() => {
          if (!isRenaming && !isConfirmingDelete) {
            onSelectFile(node.path);
          }
        }}
        className={`group relative flex items-center justify-between py-[3.5px] pr-1.5 text-[12px] cursor-pointer select-none transition-colors ${
          isActive
            ? "bg-indigo-50/90 text-slate-900 font-medium before:content-[''] before:absolute before:left-0 before:top-0 before:bottom-0 before:w-[2px] before:bg-indigo-600"
            : "text-slate-700 hover:bg-slate-100/75"
        }`}
        style={{ paddingLeft: `${BASE_PAD + depth * INDENT_STEP}px` }}
      >
        <IndentGuides depth={depth} />

        <div className="flex items-center gap-1.5 min-w-0 flex-1 pl-3.5">
          {getFileIcon(node.name)}

          {isRenaming ? (
            <input
              ref={renameInputRef}
              value={renameValue}
              onClick={(e) => e.stopPropagation()}
              onChange={(e) => setRenameValue(e.target.value)}
              onKeyDown={(e) => {
                e.stopPropagation();
                if (e.key === "Enter") {
                  e.preventDefault();
                  commitRename(node.path);
                } else if (e.key === "Escape") {
                  setRenamingPath(null);
                }
              }}
              onBlur={() => setRenamingPath(null)}
              className="flex-1 min-w-0 px-1.5 py-0 rounded border border-indigo-500 bg-white font-mono text-[11px] text-slate-900 focus:outline-none"
            />
          ) : (
            <span
              className={`truncate ${
                isModified && !isActive ? "text-amber-800" : ""
              }`}
              title={node.path}
            >
              {node.name}
            </span>
          )}
        </div>

        {/* Right side: Rename / Delete confirm / Modified 'M' indicator */}
        <div className="flex items-center gap-1 shrink-0 ml-1">
          {isConfirmingDelete ? (
            <div
              className="flex items-center gap-0.5 bg-rose-50 border border-rose-200 rounded px-1 py-0.5"
              onClick={(e) => e.stopPropagation()}
            >
              <span className="text-[10px] font-medium text-rose-700 pr-0.5">Delete?</span>
              <button
                type="button"
                title="Confirm delete"
                onClick={() => commitDelete(node.path)}
                className="p-0.5 rounded bg-rose-600 hover:bg-rose-700 text-white"
              >
                <Check className="w-2.5 h-2.5" />
              </button>
              <button
                type="button"
                title="Cancel"
                onClick={() => setConfirmDeletePath(null)}
                className="p-0.5 rounded hover:bg-rose-100 text-rose-700"
              >
                <X className="w-2.5 h-2.5" />
              </button>
            </div>
          ) : !isRenaming ? (
            <>
              <div className="opacity-0 group-hover:opacity-100 flex items-center gap-0.5 transition-opacity">
                <button
                  type="button"
                  title={`Rename ${node.name}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    startRename(node);
                  }}
                  className="p-0.5 rounded hover:bg-slate-200/90 text-slate-500 hover:text-slate-900"
                >
                  <Pencil className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  title={`Delete ${node.name}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    setConfirmDeletePath(node.path);
                  }}
                  className="p-0.5 rounded hover:bg-rose-100 text-slate-500 hover:text-rose-600"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
              {isModified && (
                <span
                  title="Modified"
                  className="w-4 text-center font-mono text-[10px] font-bold text-amber-600"
                >
                  M
                </span>
              )}
            </>
          ) : null}
        </div>
      </div>
    );
  };

  return (
    <div className="flex-1 flex flex-col min-h-0">
      {/* Compact VS Code Explorer Toolbar */}
      <div className="px-2.5 py-1.5 border-b border-slate-100 bg-white flex items-center justify-between gap-1 shrink-0 select-none">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          Explorer
        </span>
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            title="New File"
            onClick={() => startCreate("", "file")}
            className="p-1 rounded hover:bg-slate-100 text-slate-500 hover:text-slate-900 transition"
          >
            <FilePlus className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            title="New Folder"
            onClick={() => startCreate("", "folder")}
            className="p-1 rounded hover:bg-slate-100 text-slate-500 hover:text-slate-900 transition"
          >
            <FolderPlus className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            title="Collapse All Folders"
            onClick={handleCollapseAll}
            className="p-1 rounded hover:bg-slate-100 text-slate-500 hover:text-slate-900 transition"
          >
            <ChevronsDownUp className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            title="Refresh Explorer"
            onClick={handleRefresh}
            className="p-1 rounded hover:bg-slate-100 text-slate-500 hover:text-slate-900 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin text-indigo-600" : ""}`} />
          </button>
        </div>
      </div>

      {actionError && (
        <div className="px-2.5 py-1.5 bg-rose-50 border-b border-rose-200 text-[11px] text-rose-700 flex items-center justify-between gap-2 shrink-0">
          <span className="truncate">{actionError}</span>
          <button
            type="button"
            onClick={() => setActionError(null)}
            className="text-rose-500 hover:text-rose-800 shrink-0"
          >
            <X className="w-3 h-3" />
          </button>
        </div>
      )}

      {/* Tree Surface */}
      <div className="group/tree flex-1 overflow-y-auto py-1">
        {inlineCreate?.parentDir === "" && renderInlineCreateRow(0, inlineCreate.kind)}
        {files.map((node) => renderNode(node, 0))}
      </div>
    </div>
  );
};
