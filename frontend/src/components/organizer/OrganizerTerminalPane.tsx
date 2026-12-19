import React, { useCallback, useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { RefreshCw, Terminal as TerminalIcon, Trash2, X } from "lucide-react";
import { TerminalSocketClient, TerminalStatus } from "../../api/terminalSocket";

export interface OrganizerTerminalPaneProps {
  assessmentId: string;
  visible: boolean;
  onRefreshWorkspace: () => void;
  onClose: () => void;
}

export const OrganizerTerminalPane: React.FC<OrganizerTerminalPaneProps> = ({
  assessmentId,
  visible,
  onRefreshWorkspace,
  onClose
}) => {
  const [status, setStatus] = useState<TerminalStatus>("connecting");
  const [syncing, setSyncing] = useState(false);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const socketRef = useRef<TerminalSocketClient | null>(null);
  const termRef = useRef<XTerm | null>(null);
  const rafIdRef = useRef<number | null>(null);

  const safeFit = useCallback(() => {
    const el = containerRef.current;
    const fitAddon = fitRef.current;
    const term = termRef.current;
    if (!el || !fitAddon || !term) return;
    if (el.offsetWidth <= 60 || el.offsetHeight <= 40) return;
    try {
      fitAddon.fit();
      socketRef.current?.resize(term.cols, term.rows);
    } catch {
      /* Ignore transient layout measurements while resizing */
    }
  }, []);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    setStatus("connecting");

    const term = new XTerm({
      cursorBlink: true,
      cursorStyle: "bar",
      fontSize: 12.5,
      lineHeight: 1.38,
      letterSpacing: 0,
      scrollback: 5000,
      fontFamily:
        '"JetBrains Mono", "SFMono-Regular", Menlo, Monaco, Consolas, "Liberation Mono", monospace',
      theme: {
        background: "#ffffff",
        foreground: "#0f172a",
        cursor: "#4f46e5",
        cursorAccent: "#ffffff",
        selectionBackground: "#dbeafe",
        selectionForeground: "#0f172a",
        black: "#1e293b",
        red: "#dc2626",
        green: "#059669",
        yellow: "#d97706",
        blue: "#2563eb",
        magenta: "#7c3aed",
        cyan: "#0891b2",
        white: "#64748b",
        brightBlack: "#475569",
        brightRed: "#ef4444",
        brightGreen: "#10b981",
        brightYellow: "#f59e0b",
        brightBlue: "#3b82f6",
        brightMagenta: "#8b5cf6",
        brightCyan: "#06b6d4",
        brightWhite: "#0f172a"
      }
    });

    const fitAddon = new FitAddon();
    term.loadAddon(fitAddon);
    term.open(el);

    termRef.current = term;
    fitRef.current = fitAddon;

    const socket = new TerminalSocketClient(
      `org-${assessmentId}`,
      (chunk) => term.write(chunk),
      (nextStatus) => setStatus(nextStatus),
      `/ws/organizer/assessments/${encodeURIComponent(assessmentId)}/terminal`
    );
    socket.connect();
    socketRef.current = socket;

    const scheduleFit = () => {
      if (rafIdRef.current !== null) {
        window.cancelAnimationFrame(rafIdRef.current);
      }
      rafIdRef.current = window.requestAnimationFrame(() => {
        rafIdRef.current = null;
        safeFit();
      });
    };

    scheduleFit();

    const ro = new ResizeObserver(() => scheduleFit());
    ro.observe(el);

    const disposable = term.onData((data) => socket.sendInput(data));

    return () => {
      if (rafIdRef.current !== null) {
        window.cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
      ro.disconnect();
      disposable.dispose();
      socket.close();
      term.dispose();
      termRef.current = null;
      fitRef.current = null;
      socketRef.current = null;
    };
  }, [assessmentId, safeFit]);

  useEffect(() => {
    if (!visible) return;
    const timer = window.setTimeout(() => {
      safeFit();
      termRef.current?.focus();
    }, 30);
    return () => window.clearTimeout(timer);
  }, [visible, safeFit]);

  const handleClear = () => {
    termRef.current?.clear();
    termRef.current?.focus();
  };

  const handleSyncFiles = () => {
    setSyncing(true);
    try {
      onRefreshWorkspace();
    } finally {
      window.setTimeout(() => setSyncing(false), 500);
    }
  };

  const statusMeta =
    status === "connected"
      ? { dot: "bg-emerald-500", text: "text-emerald-700", label: "Connected" }
      : status === "reconnecting" || status === "connecting"
      ? {
          dot: "bg-amber-500 animate-pulse",
          text: "text-amber-700",
          label: status === "reconnecting" ? "Reconnecting" : "Connecting"
        }
      : { dot: "bg-slate-400", text: "text-slate-500", label: "Disconnected" };

  return (
    <div className="h-full w-full flex flex-col bg-white min-h-0">
      {/* Crisp Compact Studio Terminal Header Bar */}
      <div className="h-9 px-3 border-b border-[#e4e7ec] bg-[#f8fafc] flex items-center justify-between gap-2 shrink-0 select-none">
        <div className="flex items-center gap-2 min-w-0">
          <TerminalIcon className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
          <span className="text-xs font-semibold text-slate-800 truncate">Studio Terminal</span>
          <span
            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-white border border-[#e4e7ec] text-[10px] font-medium ${statusMeta.text}`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${statusMeta.dot}`} />
            {statusMeta.label}
          </span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={handleSyncFiles}
            title="Refresh Explorer and Editor after running terminal commands"
            className="px-2 py-1 rounded-md bg-white hover:bg-slate-100 border border-[#e4e7ec] text-[11px] font-medium text-slate-700 hover:text-slate-900 inline-flex items-center gap-1 transition"
          >
            <RefreshCw className={`w-3 h-3 text-indigo-600 ${syncing ? "animate-spin" : ""}`} />
            Sync Files
          </button>
          <button
            type="button"
            onClick={handleClear}
            title="Clear terminal output"
            className="px-2 py-1 rounded-md hover:bg-slate-200/60 text-[11px] font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1 transition"
          >
            <Trash2 className="w-3 h-3" />
            Clear
          </button>
          <button
            type="button"
            onClick={onClose}
            title="Hide Studio Terminal (Ctrl+`)"
            className="px-2 py-1 rounded-md hover:bg-slate-200/60 text-[11px] font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1 transition"
          >
            <X className="w-3.5 h-3.5" />
            Hide
          </button>
        </div>
      </div>

      {/* Light-mode xterm.js viewport */}
      <div
        ref={containerRef}
        onClick={() => termRef.current?.focus()}
        className="flex-1 min-h-0 w-full px-3 py-2 bg-white overflow-hidden"
      />
    </div>
  );
};
