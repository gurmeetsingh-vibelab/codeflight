import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { TerminalSocketClient, TerminalStatus } from "../../api/terminalSocket";

export interface TerminalPaneHandle {
  clear: () => void;
  focus: () => void;
  fit: () => void;
}

interface Props {
  sessionId: string;
  visible: boolean;
  onStatusChange?: (status: TerminalStatus) => void;
}

export const TerminalPane = forwardRef<TerminalPaneHandle, Props>(
  ({ sessionId, visible, onStatusChange }, ref) => {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const fitRef = useRef<FitAddon | null>(null);
    const socketRef = useRef<TerminalSocketClient | null>(null);
    const termRef = useRef<Terminal | null>(null);
    const rafIdRef = useRef<number | null>(null);

    const safeFit = () => {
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
    };

    useImperativeHandle(ref, () => ({
      clear: () => {
        termRef.current?.clear();
        termRef.current?.focus();
      },
      focus: () => {
        termRef.current?.focus();
      },
      fit: () => {
        safeFit();
      }
    }));

    useEffect(() => {
      const el = containerRef.current;
      if (!el) return;

      const term = new Terminal({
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
        sessionId,
        (chunk) => term.write(chunk),
        (nextStatus) => onStatusChange?.(nextStatus)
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
    }, [sessionId]);

    useEffect(() => {
      if (!visible) return;
      const timer = window.setTimeout(() => safeFit(), 30);
      return () => window.clearTimeout(timer);
    }, [visible]);

    return (
      <div
        ref={containerRef}
        className="h-full w-full px-3 py-2 bg-white overflow-hidden"
      />
    );
  }
);

TerminalPane.displayName = "TerminalPane";
