import React, { useEffect, useRef, useState } from "react";
import { Sparkles, Send, Square, PanelRightClose, MessageSquare, Loader2 } from "lucide-react";
import { getHarnessHistory, promptHarness } from "../../api/client";
import { MarkdownMessage } from "./MarkdownMessage";

interface Props {
  sessionId: string;
  initialPromptBudget?: number | null;
  onCollapse: () => void;
}

interface ChatTurn {
  id: string;
  role: "user" | "assistant" | "notice";
  text: string;
  cancelled?: boolean;
}

function isAbortError(err: unknown): boolean {
  if (err instanceof DOMException && err.name === "AbortError") return true;
  if (err instanceof Error && err.name === "AbortError") return true;
  return false;
}

export const AiStudioPanel: React.FC<Props> = ({
  sessionId,
  initialPromptBudget = null,
  onCollapse
}) => {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [remainingPrompts, setRemainingPrompts] = useState<number | null>(initialPromptBudget);
  const [loading, setLoading] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const stoppedManuallyRef = useRef(false);

  useEffect(() => {
    setRemainingPrompts(initialPromptBudget);
  }, [initialPromptBudget]);

  useEffect(() => {
    let active = true;
    const historyController = new AbortController();

    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    stoppedManuallyRef.current = false;
    setLoading(false);
    setError(null);
    setLoadingHistory(true);

    getHarnessHistory(sessionId, historyController.signal)
      .then((historyTurns) => {
        if (!active) return;
        const mapped: ChatTurn[] = historyTurns.map((t) => {
          if (t.cancelled && !t.content.trim()) {
            return {
              id: t.turn_id,
              role: "notice",
              text: "Response stopped",
              cancelled: true
            };
          }
          return {
            id: t.turn_id,
            role: t.role,
            text: t.content,
            cancelled: t.cancelled
          };
        });
        setTurns(mapped);
      })
      .catch(() => {
        if (active) setTurns([]);
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });

    return () => {
      active = false;
      historyController.abort();
      abortControllerRef.current?.abort();
      abortControllerRef.current = null;
    };
  }, [sessionId]);

  useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, loading]);

  const handleStop = () => {
    if (!loading) return;
    stoppedManuallyRef.current = true;
    const controller = abortControllerRef.current;
    abortControllerRef.current = null;
    controller?.abort();

    setLoading(false);
    setError(null);
    setTurns((prev) => [
      ...prev,
      {
        id: `stopped-${Date.now()}`,
        role: "notice",
        text: "Response stopped",
        cancelled: true
      }
    ]);
    window.setTimeout(() => {
      composerRef.current?.focus();
    }, 0);
  };

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    const controller = new AbortController();
    abortControllerRef.current = controller;
    stoppedManuallyRef.current = false;

    setTurns((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text: trimmed }]);
    setInput("");
    setLoading(true);
    setError(null);

    try {
      const res = await promptHarness(
        sessionId,
        {
          prompt_text: trimmed,
          mode: "chat",
          referenced_files: []
        },
        controller.signal
      );

      if (controller.signal.aborted || abortControllerRef.current !== controller) {
        return;
      }

      setRemainingPrompts(res.remaining_prompts);
      setTurns((prev) => [
        ...prev,
        {
          id: res.prompt_id,
          role: "assistant",
          text: res.response_markdown
        }
      ]);
    } catch (err) {
      if (stoppedManuallyRef.current || controller.signal.aborted || isAbortError(err)) {
        return;
      }
      setError(err instanceof Error ? err.message : "AI Assistant request failed");
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        setLoading(false);
      }
    }
  };

  return (
    <div className="h-full flex flex-col bg-white text-xs">
      {/* Clean 36px Header: AI Assistant + optional remaining prompts pill + collapse */}
      <div className="h-9 px-3 border-b border-slate-200 bg-slate-50/80 flex items-center justify-between gap-2 shrink-0 select-none">
        <div className="flex items-center gap-1.5 min-w-0">
          <Sparkles className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
          <span className="font-semibold text-slate-900 tracking-[-0.01em] truncate">
            AI Assistant
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {remainingPrompts !== null && (
            <span className="px-1.5 py-0.5 rounded-md bg-slate-100 border border-slate-200 text-slate-600 font-mono text-[10px] font-medium">
              {remainingPrompts} left
            </span>
          )}
          <button
            type="button"
            title="Collapse AI Assistant"
            onClick={onCollapse}
            className="p-1 rounded-md hover:bg-slate-200/80 text-slate-500 hover:text-slate-900 transition"
          >
            <PanelRightClose className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Conversation Feed */}
      <div className="flex-1 overflow-y-auto px-3 py-3.5 space-y-3 bg-[#fafbfc]">
        {loadingHistory ? (
          <div className="py-10 text-center text-[11px] text-slate-400 flex flex-col items-center gap-2">
            <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
            <span>Loading conversation...</span>
          </div>
        ) : (
          turns.length === 0 && (
            <div className="mt-4 px-3.5 py-4 rounded-xl bg-white border border-slate-200/90 space-y-2.5">
              <div className="flex items-center gap-2 text-slate-900 font-semibold text-xs">
                <div className="w-6 h-6 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center shrink-0">
                  <MessageSquare className="w-3.5 h-3.5" />
                </div>
                <span>AI Assistant</span>
              </div>
              <p className="text-[11px] text-slate-500 leading-relaxed">
                Ask questions about architecture, debugging strategies, edge cases, or test ideas.
                Apply edits directly in the editor or terminal.
              </p>
            </div>
          )
        )}

        {turns.map((turn) => (
          <div key={turn.id}>
            {turn.role === "user" ? (
              <div className="ml-6 px-3 py-2 rounded-xl rounded-tr-sm bg-slate-900 text-white text-[12px] whitespace-pre-wrap leading-relaxed shadow-sm">
                {turn.text}
              </div>
            ) : turn.role === "notice" ? (
              <div className="flex items-center gap-1.5 px-2.5 py-1 text-[11px] text-slate-400 select-none">
                <Square className="w-2.5 h-2.5 fill-current text-slate-300 shrink-0" />
                <span>{turn.text}</span>
              </div>
            ) : (
              <div className="mr-1 px-3 py-2.5 rounded-xl rounded-tl-sm bg-white border border-slate-200/90 shadow-[0_1px_2px_rgba(15,23,42,0.04)] space-y-1.5">
                <MarkdownMessage content={turn.text} />
                {turn.cancelled && (
                  <div className="pt-1 text-[10px] text-slate-400 flex items-center gap-1">
                    <Square className="w-2 h-2 fill-current text-slate-300 shrink-0" />
                    <span>Response stopped</span>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="mr-6 px-3 py-2 rounded-xl bg-white border border-slate-200/80 text-slate-500 text-[11px] flex items-center gap-2">
            <span className="inline-flex gap-0.5">
              <span className="w-1.5 h-1.5 rounded-full bg-indigo-400 animate-bounce [animation-delay:-0.2s]" />
              <span className="w-1.5 h-1.5 rounded-full bg-indigo-400 animate-bounce [animation-delay:-0.1s]" />
              <span className="w-1.5 h-1.5 rounded-full bg-indigo-400 animate-bounce" />
            </span>
            <span>Thinking...</span>
          </div>
        )}

        {error && (
          <div className="px-3 py-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-[11px]">
            {error}
          </div>
        )}
        <div ref={feedEndRef} />
      </div>

      {/* Clean Standalone Composer */}
      <div className="p-2.5 bg-white border-t border-slate-200 shrink-0">
        <div className="flex items-end gap-1.5 rounded-xl border border-slate-200 focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/15 bg-slate-50/60 focus-within:bg-white px-2 py-1.5 transition">
          <textarea
            ref={composerRef}
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="Ask a question... (Enter to send)"
            className="flex-1 resize-none bg-transparent px-1 py-0.5 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none leading-relaxed"
          />
          {loading ? (
            <button
              type="button"
              onClick={handleStop}
              title="Stop response"
              aria-label="Stop response"
              className="px-2 py-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200/90 text-[11px] font-medium inline-flex items-center gap-1 shrink-0 transition"
            >
              <Square className="w-3 h-3 fill-current" />
              Stop
            </button>
          ) : (
            <button
              type="button"
              onClick={handleSend}
              disabled={!input.trim()}
              title="Send message"
              className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-35 text-white shrink-0 transition"
            >
              <Send className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
