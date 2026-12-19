import React, { useEffect, useRef, useState } from "react";
import { Sparkles, Send, PanelRightClose, MessageSquare } from "lucide-react";
import { promptHarness } from "../../api/client";
import { MarkdownMessage } from "./MarkdownMessage";

interface Props {
  sessionId: string;
  initialPromptBudget?: number | null;
  onCollapse: () => void;
}

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  text: string;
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
  const [error, setError] = useState<string | null>(null);
  const feedEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, loading]);

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    setTurns((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text: trimmed }]);
    setInput("");
    setLoading(true);
    setError(null);

    try {
      const res = await promptHarness(sessionId, {
        prompt_text: trimmed,
        mode: "chat",
        referenced_files: []
      });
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
      setError(err instanceof Error ? err.message : "AI Assistant request failed");
    } finally {
      setLoading(false);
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
        {turns.length === 0 && (
          <div className="mt-4 px-3.5 py-4 rounded-xl bg-white border border-slate-200/90 space-y-2.5">
            <div className="flex items-center gap-2 text-slate-900 font-semibold text-xs">
              <div className="w-6 h-6 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center shrink-0">
                <MessageSquare className="w-3.5 h-3.5" />
              </div>
              <span>AI Assistant</span>
            </div>
            <p className="text-[11px] text-slate-500 leading-relaxed">
              Ask questions about architecture, debugging strategies, edge cases, or test ideas. Apply edits directly in the editor or terminal.
            </p>
          </div>
        )}

        {turns.map((turn) => (
          <div key={turn.id}>
            {turn.role === "user" ? (
              <div className="ml-6 px-3 py-2 rounded-xl rounded-tr-sm bg-slate-900 text-white text-[12px] whitespace-pre-wrap leading-relaxed shadow-sm">
                {turn.text}
              </div>
            ) : (
              <div className="mr-1 px-3 py-2.5 rounded-xl rounded-tl-sm bg-white border border-slate-200/90 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
                <MarkdownMessage content={turn.text} />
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
          <button
            type="button"
            onClick={handleSend}
            disabled={loading || !input.trim()}
            title="Send message"
            className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-35 text-white shrink-0 transition"
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
