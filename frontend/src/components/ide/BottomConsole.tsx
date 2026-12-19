import React, { useRef, useState } from "react";
import {
  TerminalSquare,
  NotebookPen,
  ChevronDown,
  ChevronUp,
  Maximize2,
  Minimize2,
  Plus,
  Eraser
} from "lucide-react";
import { submitHypothesis } from "../../api/client";
import { TerminalStatus } from "../../api/terminalSocket";
import { TerminalPane, TerminalPaneHandle } from "./TerminalPane";

export type ConsoleTab = "terminal" | "notes";

interface Props {
  sessionId: string;
  activePath: string | null;
  open: boolean;
  maximized: boolean;
  activeTab: ConsoleTab;
  onTabChange: (tab: ConsoleTab) => void;
  onToggleOpen: () => void;
  onToggleMaximize: () => void;
}

interface NoteItem {
  id: string;
  text: string;
  time: string;
}

export const BottomConsole: React.FC<Props> = ({
  sessionId,
  activePath,
  open,
  maximized,
  activeTab,
  onTabChange,
  onToggleOpen,
  onToggleMaximize
}) => {
  const [termStatus, setTermStatus] = useState<TerminalStatus>("connecting");
  const [noteText, setNoteText] = useState("");
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const terminalRef = useRef<TerminalPaneHandle | null>(null);

  const handleTabClick = (tab: ConsoleTab) => {
    if (!open) onToggleOpen();
    onTabChange(tab);
  };

  const handleAddNote = async () => {
    const trimmed = noteText.trim();
    if (trimmed.length < 10) return;
    const res = await submitHypothesis(sessionId, trimmed, activePath ? [activePath] : []);
    setNotes((prev) => [
      {
        id: res.event_id,
        text: trimmed,
        time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      },
      ...prev
    ]);
    setNoteText("");
  };

  const statusColor =
    termStatus === "connected"
      ? "bg-emerald-500"
      : termStatus === "closed"
      ? "bg-slate-400"
      : "bg-amber-500 animate-pulse";

  return (
    <div className="h-full flex flex-col bg-white">
      {/* Compact 32px Terminal / Notes Bar with Clear, Maximize & Collapse Controls */}
      <div className="h-8 px-2.5 bg-slate-50/80 border-b border-slate-200 flex items-center justify-between text-[11px] shrink-0 select-none">
        <div className="flex items-center gap-1 h-full">
          <button
            type="button"
            onClick={() => handleTabClick("terminal")}
            className={`h-full px-2.5 flex items-center gap-1.5 border-b-2 transition ${
              open && activeTab === "terminal"
                ? "border-slate-900 text-slate-900 font-semibold"
                : "border-transparent text-slate-500 hover:text-slate-900"
            }`}
          >
            <TerminalSquare className="w-3 h-3" />
            <span>Terminal</span>
            <span
              title={`Terminal status: ${termStatus}`}
              className={`w-1.5 h-1.5 rounded-full ${statusColor}`}
            />
          </button>

          <button
            type="button"
            onClick={() => handleTabClick("notes")}
            className={`h-full px-2.5 flex items-center gap-1.5 border-b-2 transition ${
              open && activeTab === "notes"
                ? "border-slate-900 text-slate-900 font-semibold"
                : "border-transparent text-slate-500 hover:text-slate-900"
            }`}
          >
            <NotebookPen className="w-3 h-3" />
            <span>Engineering Notes</span>
            {notes.length > 0 && (
              <span className="px-1.5 py-0 rounded-full bg-slate-200/80 text-slate-700 font-mono text-[10px]">
                {notes.length}
              </span>
            )}
          </button>
        </div>

        <div className="flex items-center gap-1">
          {open && activeTab === "terminal" && (
            <button
              type="button"
              title="Clear Terminal"
              onClick={() => terminalRef.current?.clear()}
              className="px-1.5 py-0.5 rounded-md hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 inline-flex items-center gap-1 text-[10.5px] font-medium transition"
            >
              <Eraser className="w-3 h-3" />
              <span className="hidden sm:inline">Clear</span>
            </button>
          )}
          {open && (
            <button
              type="button"
              title={maximized ? "Restore Terminal Height" : "Maximize Terminal"}
              onClick={onToggleMaximize}
              className="p-1 rounded-md hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition"
            >
              {maximized ? (
                <Minimize2 className="w-3.5 h-3.5" />
              ) : (
                <Maximize2 className="w-3.5 h-3.5" />
              )}
            </button>
          )}
          <button
            type="button"
            title={open ? "Collapse Terminal" : "Expand Terminal"}
            onClick={onToggleOpen}
            className="p-1 rounded-md hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition"
          >
            {open ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {open && (
        <div className="flex-1 min-h-0 relative">
          <div className={`h-full ${activeTab === "terminal" ? "block" : "hidden"}`}>
            <TerminalPane
              ref={terminalRef}
              sessionId={sessionId}
              visible={open && activeTab === "terminal"}
              onStatusChange={setTermStatus}
            />
          </div>

          <div
            className={`h-full overflow-y-auto p-3 text-xs bg-[#fafbfc] ${
              activeTab === "notes" ? "block" : "hidden"
            }`}
          >
            <div className="max-w-3xl space-y-2.5">
              <div className="flex gap-2">
                <input
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleAddNote()}
                  placeholder="Log a root-cause hypothesis or architecture note (Enter to save)..."
                  className="flex-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15"
                />
                <button
                  type="button"
                  onClick={handleAddNote}
                  disabled={noteText.trim().length < 10}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-35 text-white font-semibold flex items-center gap-1 transition"
                >
                  <Plus className="w-3.5 h-3.5" /> Save Note
                </button>
              </div>
              {notes.map((n) => (
                <div
                  key={n.id}
                  className="px-3 py-2 rounded-lg bg-white border border-slate-200/90 flex items-center justify-between gap-4"
                >
                  <span className="text-slate-800">{n.text}</span>
                  <span className="text-[10px] font-mono text-slate-400 shrink-0">{n.time}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
