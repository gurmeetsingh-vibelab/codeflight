import React, { useEffect, useState } from "react";
import { AlertTriangle, Clock, Loader2, OctagonX, RotateCcw, Trash2, X } from "lucide-react";

interface ConfirmDeleteModalProps {
  open: boolean;
  title: string;
  description: string;
  consequence?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  checkboxLabel?: string;
  checkboxDescription?: string;
  checkboxDefaultChecked?: boolean;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: (checked: boolean) => void | Promise<void>;
}

export const ConfirmDeleteModal: React.FC<ConfirmDeleteModalProps> = ({
  open,
  title,
  description,
  consequence,
  confirmLabel = "Delete",
  cancelLabel = "Cancel",
  checkboxLabel,
  checkboxDescription,
  checkboxDefaultChecked = true,
  loading = false,
  error = null,
  onCancel,
  onConfirm
}) => {
  const [checked, setChecked] = useState(checkboxDefaultChecked);

  useEffect(() => {
    if (open) {
      setChecked(checkboxDefaultChecked);
    }
  }, [open, checkboxDefaultChecked]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !loading) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, loading, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 backdrop-blur-[1px] p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-delete-modal-title"
      onClick={() => {
        if (!loading) onCancel();
      }}
    >
      <div
        className="w-full max-w-md rounded-2xl bg-white border border-[#e4e7ec] shadow-xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="p-5 flex items-start gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-rose-50 border border-rose-200/80 text-rose-600 flex items-center justify-center shrink-0">
            <AlertTriangle className="w-5 h-5" />
          </div>
          <div className="flex-1 min-w-0 space-y-1.5">
            <div className="flex items-start justify-between gap-2">
              <h3
                id="confirm-delete-modal-title"
                className="text-sm font-semibold text-slate-900 leading-snug"
              >
                {title}
              </h3>
              <button
                type="button"
                disabled={loading}
                onClick={onCancel}
                aria-label="Close modal"
                className="p-1 -mr-1 -mt-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 disabled:opacity-40 transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">{description}</p>
          </div>
        </div>

        <div className="px-5 pb-5 space-y-3">
          {consequence && (
            <div className="rounded-xl bg-rose-50/70 border border-rose-200/70 px-3.5 py-2.5 text-[11px] text-rose-800 leading-relaxed">
              {consequence}
            </div>
          )}

          {checkboxLabel && (
            <label className="flex items-start gap-2.5 rounded-xl bg-slate-50 border border-[#e4e7ec] px-3.5 py-3 cursor-pointer hover:border-slate-300 transition">
              <input
                type="checkbox"
                disabled={loading}
                checked={checked}
                onChange={(e) => setChecked(e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-rose-600 focus:ring-rose-500"
              />
              <span className="space-y-0.5">
                <span className="block text-xs font-medium text-slate-800">{checkboxLabel}</span>
                {checkboxDescription && (
                  <span className="block text-[11px] text-slate-500 leading-relaxed">
                    {checkboxDescription}
                  </span>
                )}
              </span>
            </label>
          )}

          {error && (
            <div className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          )}
        </div>

        <div className="px-5 py-3.5 bg-slate-50/80 border-t border-[#e4e7ec] flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 disabled:opacity-50 text-xs font-semibold text-slate-700 transition"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => onConfirm(checked)}
            className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 disabled:opacity-60 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-xs"
          >
            {loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Trash2 className="w-3.5 h-3.5" />
            )}
            {loading ? "Deleting..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

interface ConfirmStopModalProps {
  open: boolean;
  title: string;
  description: string;
  consequence?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: () => void | Promise<void>;
}

export const ConfirmStopModal: React.FC<ConfirmStopModalProps> = ({
  open,
  title,
  description,
  consequence,
  confirmLabel = "Stop",
  cancelLabel = "Cancel",
  loading = false,
  error = null,
  onCancel,
  onConfirm
}) => {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !loading) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, loading, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 backdrop-blur-[1px] p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-stop-modal-title"
      onClick={() => {
        if (!loading) onCancel();
      }}
    >
      <div
        className="w-full max-w-md rounded-2xl bg-white border border-[#e4e7ec] shadow-xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="p-5 flex items-start gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-amber-50 border border-amber-200/80 text-amber-600 flex items-center justify-center shrink-0">
            <OctagonX className="w-5 h-5" />
          </div>
          <div className="flex-1 min-w-0 space-y-1.5">
            <div className="flex items-start justify-between gap-2">
              <h3
                id="confirm-stop-modal-title"
                className="text-sm font-semibold text-slate-900 leading-snug"
              >
                {title}
              </h3>
              <button
                type="button"
                disabled={loading}
                onClick={onCancel}
                aria-label="Close modal"
                className="p-1 -mr-1 -mt-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 disabled:opacity-40 transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">{description}</p>
          </div>
        </div>

        {(consequence || error) && (
          <div className="px-5 pb-5 space-y-3">
            {consequence && (
              <div className="rounded-xl bg-amber-50/70 border border-amber-200/70 px-3.5 py-2.5 text-[11px] text-amber-900 leading-relaxed">
                {consequence}
              </div>
            )}
            {error && (
              <div className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700">
                {error}
              </div>
            )}
          </div>
        )}

        <div className="px-5 py-3.5 bg-slate-50/80 border-t border-[#e4e7ec] flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 disabled:opacity-50 text-xs font-semibold text-slate-700 transition"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => onConfirm()}
            className="px-4 py-2 rounded-xl bg-amber-600 hover:bg-amber-700 disabled:opacity-60 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-xs"
          >
            {loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <OctagonX className="w-3.5 h-3.5" />
            )}
            {loading ? "Stopping..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

interface RestartTimerModalProps {
  open: boolean;
  title: string;
  subtitle?: string;
  description?: string;
  defaultMinutes?: number;
  showReopenToggle?: boolean;
  defaultReopenStopped?: boolean;
  confirmLabel?: string;
  cancelLabel?: string;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: (timeLimitMinutes: number, reopenStoppedSessions: boolean) => void | Promise<void>;
}

const PRESET_MINUTES = [30, 45, 60, 90, 120];

function clampMinutes(value: number): number {
  if (!Number.isFinite(value)) return 60;
  return Math.min(300, Math.max(5, Math.round(value)));
}

export const RestartTimerModal: React.FC<RestartTimerModalProps> = ({
  open,
  title,
  subtitle,
  description,
  defaultMinutes = 60,
  showReopenToggle = false,
  defaultReopenStopped = true,
  confirmLabel = "Restart",
  cancelLabel = "Cancel",
  loading = false,
  error = null,
  onCancel,
  onConfirm
}) => {
  const [minutesInput, setMinutesInput] = useState<string>(String(clampMinutes(defaultMinutes)));
  const [reopenStopped, setReopenStopped] = useState<boolean>(defaultReopenStopped);
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setMinutesInput(String(clampMinutes(defaultMinutes)));
      setReopenStopped(defaultReopenStopped);
      setValidationError(null);
    }
  }, [open, defaultMinutes, defaultReopenStopped]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !loading) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, loading, onCancel]);

  if (!open) return null;

  const parsedMinutes = Number(minutesInput);
  const isValidMinutes =
    minutesInput.trim() !== "" &&
    Number.isInteger(parsedMinutes) &&
    parsedMinutes >= 5 &&
    parsedMinutes <= 300;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!isValidMinutes) {
      setValidationError("Enter a whole number between 5 and 300 minutes.");
      return;
    }
    setValidationError(null);
    onConfirm(parsedMinutes, reopenStopped);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 backdrop-blur-[1px] p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="restart-timer-modal-title"
      onClick={() => {
        if (!loading) onCancel();
      }}
    >
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md rounded-2xl bg-white border border-[#e4e7ec] shadow-xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="p-5 flex items-start gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-indigo-50 border border-indigo-200/80 text-indigo-600 flex items-center justify-center shrink-0">
            <Clock className="w-5 h-5" />
          </div>
          <div className="flex-1 min-w-0 space-y-1">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3
                  id="restart-timer-modal-title"
                  className="text-sm font-semibold text-slate-900 leading-snug"
                >
                  {title}
                </h3>
                {subtitle && (
                  <p className="text-[11px] font-medium text-slate-500 mt-0.5 truncate">
                    {subtitle}
                  </p>
                )}
              </div>
              <button
                type="button"
                disabled={loading}
                onClick={onCancel}
                aria-label="Close modal"
                className="p-1 -mr-1 -mt-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 disabled:opacity-40 transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            {description && (
              <p className="text-xs text-slate-600 leading-relaxed pt-0.5">{description}</p>
            )}
          </div>
        </div>

        <div className="px-5 pb-5 space-y-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor="restart-time-limit-input"
                className="text-xs font-semibold text-slate-800"
              >
                Time Limit (minutes)
              </label>
              <span className="text-[11px] text-slate-400 font-mono">5–300 min</span>
            </div>
            <input
              id="restart-time-limit-input"
              type="number"
              min={5}
              max={300}
              step={1}
              required
              disabled={loading}
              value={minutesInput}
              onChange={(e) => {
                setMinutesInput(e.target.value);
                if (validationError) setValidationError(null);
              }}
              className="saas-input w-full px-3.5 py-2.5 rounded-xl text-sm font-mono text-slate-900"
            />
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              {PRESET_MINUTES.map((preset) => {
                const selected = parsedMinutes === preset;
                return (
                  <button
                    key={preset}
                    type="button"
                    disabled={loading}
                    onClick={() => {
                      setMinutesInput(String(preset));
                      setValidationError(null);
                    }}
                    className={`px-2.5 py-1 rounded-lg border text-[11px] font-mono font-medium transition ${
                      selected
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-slate-50 text-slate-600 border-[#e4e7ec] hover:bg-slate-100"
                    }`}
                  >
                    {preset}m
                  </button>
                );
              })}
            </div>
          </div>

          {showReopenToggle && (
            <label className="flex items-start gap-2.5 rounded-xl bg-slate-50 border border-[#e4e7ec] px-3.5 py-3 cursor-pointer hover:border-slate-300 transition">
              <input
                type="checkbox"
                disabled={loading}
                checked={reopenStopped}
                onChange={(e) => setReopenStopped(e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              <span className="space-y-0.5">
                <span className="block text-xs font-medium text-slate-800">
                  Reopen stopped candidate sessions
                </span>
                <span className="block text-[11px] text-slate-500 leading-relaxed">
                  Re-activates previously stopped or expired candidate workspaces with the new time
                  limit.
                </span>
              </span>
            </label>
          )}

          {(validationError || error) && (
            <div className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700">
              {validationError || error}
            </div>
          )}
        </div>

        <div className="px-5 py-3.5 bg-slate-50/80 border-t border-[#e4e7ec] flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="px-3.5 py-2 rounded-xl border border-[#d0d5dd] bg-white hover:bg-slate-50 disabled:opacity-50 text-xs font-semibold text-slate-700 transition"
          >
            {cancelLabel}
          </button>
          <button
            type="submit"
            disabled={loading || !isValidMinutes}
            className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-xs"
          >
            {loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RotateCcw className="w-3.5 h-3.5" />
            )}
            {loading ? "Restarting..." : confirmLabel}
          </button>
        </div>
      </form>
    </div>
  );
};
