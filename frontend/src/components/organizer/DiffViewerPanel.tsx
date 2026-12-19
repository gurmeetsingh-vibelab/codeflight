import React, { useEffect, useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileCode2,
  FileMinus2,
  FilePlus2,
  GitCompare
} from "lucide-react";
import { FileChangeSummary } from "../../api/organizerApi";

export type DiffChangeType = "created" | "modified" | "deleted";

export interface DiffLine {
  type: "add" | "del" | "ctx" | "meta";
  oldLine: number | null;
  newLine: number | null;
  text: string;
}

export interface DiffHunk {
  header: string;
  contextLabel: string;
  oldStart: number;
  newStart: number;
  lines: DiffLine[];
}

export interface ParsedDiffFile {
  filePath: string;
  changeType: DiffChangeType;
  addedCount: number;
  removedCount: number;
  hunks: DiffHunk[];
}

export function isEphemeralDiffPath(path: string): boolean {
  const normalized = path.replace(/\\/g, "/").toLowerCase();
  return (
    normalized.includes("__pycache__/") ||
    normalized.includes(".pytest_cache/") ||
    normalized.includes(".mypy_cache/") ||
    normalized.includes(".ruff_cache/") ||
    normalized.endsWith(".pyc") ||
    normalized.endsWith(".pyo") ||
    normalized.endsWith(".pyd")
  );
}

function normalizeDiffPath(raw: string): string {
  let cleaned = raw.trim();
  if (cleaned.startsWith('"') && cleaned.endsWith('"')) {
    cleaned = cleaned.slice(1, -1);
  }
  if (cleaned.startsWith("a/") || cleaned.startsWith("b/")) {
    cleaned = cleaned.slice(2);
  }
  return cleaned.replace(/^\/+/, "");
}

function parseHunkHeader(
  line: string
): { oldStart: number; newStart: number; rangeText: string; contextLabel: string } | null {
  const match = /^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@(.*)$/.exec(line);
  if (!match) return null;
  const oldStart = Number.parseInt(match[1], 10) || 1;
  const newStart = Number.parseInt(match[2], 10) || 1;
  const contextLabel = (match[3] ?? "").trim();
  const rangeEndIdx = line.indexOf("@@", 2);
  const rangeText = rangeEndIdx > 0 ? line.slice(0, rangeEndIdx + 2) : line;
  return { oldStart, newStart, rangeText, contextLabel };
}

export function parseUnifiedDiff(diffText: string): ParsedDiffFile[] {
  if (!diffText || !diffText.trim()) return [];

  const rawLines = diffText.replace(/\r\n/g, "\n").split("\n");
  const files: ParsedDiffFile[] = [];

  let current: ParsedDiffFile | null = null;
  let currentHunk: DiffHunk | null = null;
  let oldLineNum = 0;
  let newLineNum = 0;
  let pendingOldPath: string | null = null;

  const commitCurrent = () => {
    if (!current) return;
    if (currentHunk) {
      current.hunks.push(currentHunk);
      currentHunk = null;
    }
    if (current.filePath && !isEphemeralDiffPath(current.filePath)) {
      files.push(current);
    }
    current = null;
    pendingOldPath = null;
  };

  for (let i = 0; i < rawLines.length; i++) {
    const line = rawLines[i];

    // Standard git diff file boundary
    if (line.startsWith("diff --git ")) {
      commitCurrent();
      const gitMatch = /^diff --git\s+(?:"?a\/(.+?)"?)\s+(?:"?b\/(.+?)"?)$/.exec(line);
      const fallbackPath = gitMatch ? normalizeDiffPath(gitMatch[2]) : "";
      current = {
        filePath: fallbackPath,
        changeType: "modified",
        addedCount: 0,
        removedCount: 0,
        hunks: []
      };
      pendingOldPath = gitMatch ? normalizeDiffPath(gitMatch[1]) : null;
      continue;
    }

    // Support diffs that start directly with --- / +++ without `diff --git`
    if (line.startsWith("--- ") && !current) {
      current = {
        filePath: "",
        changeType: "modified",
        addedCount: 0,
        removedCount: 0,
        hunks: []
      };
    }

    if (!current) continue;

    if (line.startsWith("new file mode")) {
      current.changeType = "created";
      continue;
    }
    if (line.startsWith("deleted file mode")) {
      current.changeType = "deleted";
      continue;
    }
    if (line.startsWith("rename to ")) {
      current.filePath = normalizeDiffPath(line.slice("rename to ".length));
      continue;
    }
    if (line.startsWith("--- ")) {
      const oldTarget = line.slice(4).trim();
      if (oldTarget === "/dev/null") {
        current.changeType = "created";
      } else {
        pendingOldPath = normalizeDiffPath(oldTarget);
        if (!current.filePath) {
          current.filePath = pendingOldPath;
        }
      }
      continue;
    }
    if (line.startsWith("+++ ")) {
      const newTarget = line.slice(4).trim();
      if (newTarget === "/dev/null") {
        current.changeType = "deleted";
        if (!current.filePath && pendingOldPath) {
          current.filePath = pendingOldPath;
        }
      } else {
        current.filePath = normalizeDiffPath(newTarget);
      }
      continue;
    }

    if (
      line.startsWith("index ") ||
      line.startsWith("old mode ") ||
      line.startsWith("new mode ") ||
      line.startsWith("similarity index ") ||
      line.startsWith("rename from ") ||
      line.startsWith("Binary files ")
    ) {
      continue;
    }

    if (line.startsWith("@@ ")) {
      if (currentHunk) {
        current.hunks.push(currentHunk);
      }
      const parsed = parseHunkHeader(line);
      oldLineNum = parsed?.oldStart ?? 1;
      newLineNum = parsed?.newStart ?? 1;
      currentHunk = {
        header: parsed?.rangeText ?? line,
        contextLabel: parsed?.contextLabel ?? "",
        oldStart: oldLineNum,
        newStart: newLineNum,
        lines: []
      };
      continue;
    }

    if (!currentHunk) continue;

    if (line.startsWith("+")) {
      current.addedCount += 1;
      currentHunk.lines.push({
        type: "add",
        oldLine: null,
        newLine: newLineNum++,
        text: line.slice(1)
      });
    } else if (line.startsWith("-")) {
      current.removedCount += 1;
      currentHunk.lines.push({
        type: "del",
        oldLine: oldLineNum++,
        newLine: null,
        text: line.slice(1)
      });
    } else if (line.startsWith("\\")) {
      currentHunk.lines.push({
        type: "meta",
        oldLine: null,
        newLine: null,
        text: line
      });
    } else if (line.startsWith(" ") || (line === "" && i < rawLines.length - 1)) {
      currentHunk.lines.push({
        type: "ctx",
        oldLine: oldLineNum++,
        newLine: newLineNum++,
        text: line.startsWith(" ") ? line.slice(1) : ""
      });
    }
  }

  commitCurrent();
  return files;
}

interface Props {
  diffText: string;
  fileSummaries?: FileChangeSummary[];
  onOpenFile?: (path: string) => void;
  compact?: boolean;
}

const CHANGE_BADGE: Record<DiffChangeType, { label: string; className: string }> = {
  created: {
    label: "Created",
    className: "bg-emerald-50 text-emerald-700 border-emerald-200/80"
  },
  modified: {
    label: "Modified",
    className: "bg-amber-50 text-amber-700 border-amber-200/80"
  },
  deleted: {
    label: "Deleted",
    className: "bg-rose-50 text-rose-700 border-rose-200/80"
  }
};

function FileTypeIcon({ changeType }: { changeType: DiffChangeType }) {
  if (changeType === "created") {
    return <FilePlus2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />;
  }
  if (changeType === "deleted") {
    return <FileMinus2 className="w-3.5 h-3.5 text-rose-600 shrink-0" />;
  }
  return <FileCode2 className="w-3.5 h-3.5 text-indigo-600 shrink-0" />;
}

export const DiffViewerPanel: React.FC<Props> = ({
  diffText,
  fileSummaries,
  onOpenFile,
  compact = false
}) => {
  const sections = useMemo(() => parseUnifiedDiff(diffText), [diffText]);

  const summaryMap = useMemo(() => {
    const map = new Map<string, FileChangeSummary>();
    if (!fileSummaries) return map;
    for (const item of fileSummaries) {
      const normalized = item.path.replace(/\\/g, "/").replace(/^\/+/, "");
      map.set(normalized, item);
    }
    return map;
  }, [fileSummaries]);

  const [collapsedMap, setCollapsedMap] = useState<Record<string, boolean>>({});

  useEffect(() => {
    // In compact mode, keep the first file expanded and collapse additional files if > 2
    if (compact && sections.length > 2) {
      const initial: Record<string, boolean> = {};
      sections.forEach((sec, idx) => {
        initial[sec.filePath] = idx > 0;
      });
      setCollapsedMap(initial);
    } else {
      setCollapsedMap({});
    }
  }, [compact, sections]);

  const totalAdded = useMemo(
    () => sections.reduce((sum, s) => sum + s.addedCount, 0),
    [sections]
  );
  const totalRemoved = useMemo(
    () => sections.reduce((sum, s) => sum + s.removedCount, 0),
    [sections]
  );

  const toggleFile = (filePath: string) => {
    setCollapsedMap((prev) => ({ ...prev, [filePath]: !prev[filePath] }));
  };

  const setAllCollapsed = (collapsed: boolean) => {
    const next: Record<string, boolean> = {};
    for (const sec of sections) {
      next[sec.filePath] = collapsed;
    }
    setCollapsedMap(next);
  };

  if (sections.length === 0) {
    return (
      <div
        className={`${
          compact
            ? "rounded-xl border border-[#e4e7ec] bg-white p-5"
            : "h-full flex items-center justify-center bg-[#f8f9fb] p-8"
        }`}
      >
        <div className="max-w-sm mx-auto text-center space-y-2">
          <div className="w-9 h-9 rounded-xl bg-slate-100 text-slate-400 flex items-center justify-center mx-auto">
            <GitCompare className="w-4 h-4" />
          </div>
          <div className="text-xs font-semibold text-slate-800">No workspace changes yet</div>
          <p className="text-xs text-slate-500 leading-relaxed">
            Changes made by the Workspace Agent or saved in the editor will appear here as a clean
            file-by-file diff.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div
      className={
        compact
          ? "space-y-3"
          : "h-full overflow-y-auto bg-[#f8f9fb] p-4 space-y-3.5"
      }
    >
      {/* Summary Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <div className="flex items-center gap-2 text-xs text-slate-600">
          <span className="font-semibold text-slate-800">
            {sections.length} file{sections.length === 1 ? "" : "s"} changed
          </span>
          <span className="text-slate-300">·</span>
          <span className="font-mono text-[11px] font-medium text-emerald-700">
            +{totalAdded}
          </span>
          <span className="font-mono text-[11px] font-medium text-rose-600">
            -{totalRemoved}
          </span>
        </div>

        {sections.length > 1 && (
          <div className="flex items-center gap-1.5 text-[11px]">
            <button
              type="button"
              onClick={() => setAllCollapsed(false)}
              className="px-2 py-0.5 rounded-md text-slate-500 hover:text-slate-800 hover:bg-white border border-transparent hover:border-[#e4e7ec] transition"
            >
              Expand all
            </button>
            <button
              type="button"
              onClick={() => setAllCollapsed(true)}
              className="px-2 py-0.5 rounded-md text-slate-500 hover:text-slate-800 hover:bg-white border border-transparent hover:border-[#e4e7ec] transition"
            >
              Collapse all
            </button>
          </div>
        )}
      </div>

      {/* File Diff Cards */}
      {sections.map((section) => {
        const isCollapsed = Boolean(collapsedMap[section.filePath]);
        const summary = summaryMap.get(section.filePath);
        const effectiveType: DiffChangeType = summary?.change_type ?? section.changeType;
        const badge = CHANGE_BADGE[effectiveType];

        return (
          <div
            key={section.filePath}
            className="rounded-xl border border-[#e4e7ec] bg-white overflow-hidden shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
          >
            {/* Card Header */}
            <div className="px-3.5 py-2.5 bg-[#fafbfc] border-b border-[#e4e7ec] space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => toggleFile(section.filePath)}
                  className="flex items-center gap-2 min-w-0 text-left group"
                >
                  {isCollapsed ? (
                    <ChevronRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-slate-700 shrink-0" />
                  ) : (
                    <ChevronDown className="w-3.5 h-3.5 text-slate-400 group-hover:text-slate-700 shrink-0" />
                  )}
                  <FileTypeIcon changeType={effectiveType} />
                  <span className="font-mono text-xs font-medium text-slate-900 truncate">
                    {section.filePath}
                  </span>
                </button>

                <div className="flex items-center gap-2 shrink-0">
                  <span
                    className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${badge.className}`}
                  >
                    {badge.label}
                  </span>

                  <span className="font-mono text-[11px] inline-flex items-center gap-1">
                    {section.addedCount > 0 && (
                      <span className="text-emerald-700 font-medium">+{section.addedCount}</span>
                    )}
                    {section.removedCount > 0 && (
                      <span className="text-rose-600 font-medium">-{section.removedCount}</span>
                    )}
                  </span>

                  {onOpenFile && effectiveType !== "deleted" && (
                    <button
                      type="button"
                      onClick={() => onOpenFile(section.filePath)}
                      className="px-2 py-1 rounded-lg bg-white hover:bg-indigo-50 border border-[#e4e7ec] hover:border-indigo-200 text-[11px] font-medium text-slate-700 hover:text-indigo-700 inline-flex items-center gap-1 transition"
                    >
                      <ExternalLink className="w-3 h-3" />
                      {compact ? "Open" : "Open File"}
                    </button>
                  )}
                </div>
              </div>

              {summary?.purpose_summary && (
                <p className="text-xs text-slate-600 leading-relaxed pl-6">
                  {summary.purpose_summary}
                </p>
              )}
            </div>

            {/* Code Diff Table */}
            {!isCollapsed && (
              <div
                className={`overflow-x-auto bg-white ${
                  compact ? "max-h-64 overflow-y-auto" : ""
                }`}
              >
                {section.hunks.length === 0 ? (
                  <div className="px-4 py-3 text-xs text-slate-400 italic">
                    File metadata updated (no textual line changes).
                  </div>
                ) : (
                  <table
                    className={`w-full border-collapse font-mono ${
                      compact ? "text-[11px] leading-[1.55]" : "text-xs leading-[1.6]"
                    }`}
                  >
                    <tbody>
                      {section.hunks.map((hunk, hunkIdx) => (
                        <React.Fragment key={hunkIdx}>
                          <tr className="bg-slate-50/90 border-y border-slate-200/60">
                            <td
                              colSpan={3}
                              className="px-3 py-1 text-[11px] text-slate-500 font-medium select-none"
                            >
                              <span className="text-indigo-600/80">{hunk.header}</span>
                              {hunk.contextLabel && (
                                <span className="ml-2 text-slate-500 font-normal">
                                  {hunk.contextLabel}
                                </span>
                              )}
                            </td>
                          </tr>
                          {hunk.lines.map((line, lineIdx) => {
                            const rowBg =
                              line.type === "add"
                                ? "bg-emerald-50/70"
                                : line.type === "del"
                                ? "bg-rose-50/70"
                                : line.type === "meta"
                                ? "bg-slate-50/50"
                                : "bg-white";

                            const gutterBg =
                              line.type === "add"
                                ? "bg-emerald-100/50 text-emerald-700/80 border-r border-emerald-200/50"
                                : line.type === "del"
                                ? "bg-rose-100/50 text-rose-700/80 border-r border-rose-200/50"
                                : "bg-slate-50/40 text-slate-400 border-r border-slate-100";

                            const textColor =
                              line.type === "add"
                                ? "text-emerald-950"
                                : line.type === "del"
                                ? "text-rose-950"
                                : line.type === "meta"
                                ? "text-slate-400 italic"
                                : "text-slate-700";

                            const marker =
                              line.type === "add"
                                ? "+"
                                : line.type === "del"
                                ? "-"
                                : line.type === "meta"
                                ? ""
                                : " ";

                            const markerColor =
                              line.type === "add"
                                ? "text-emerald-600"
                                : line.type === "del"
                                ? "text-rose-600"
                                : "text-slate-300";

                            return (
                              <tr key={lineIdx} className={rowBg}>
                                <td
                                  className={`w-10 px-2 py-0.5 text-right select-none tabular-nums text-[10px] align-top ${gutterBg}`}
                                >
                                  {line.oldLine ?? ""}
                                </td>
                                <td
                                  className={`w-10 px-2 py-0.5 text-right select-none tabular-nums text-[10px] align-top ${gutterBg}`}
                                >
                                  {line.newLine ?? ""}
                                </td>
                                <td className={`px-3 py-0.5 whitespace-pre align-top ${textColor}`}>
                                  {marker && (
                                    <span className={`inline-block w-3.5 select-none ${markerColor}`}>
                                      {marker}
                                    </span>
                                  )}
                                  <span>{line.text || " "}</span>
                                </td>
                              </tr>
                            );
                          })}
                        </React.Fragment>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
