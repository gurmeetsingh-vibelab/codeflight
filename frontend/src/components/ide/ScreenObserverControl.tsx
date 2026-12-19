import React, { useCallback, useEffect, useRef, useState } from "react";
import { Monitor, MonitorOff } from "lucide-react";
import { sendScreenObservation } from "../../api/client";

export interface ScreenObserverControlProps {
  sessionId: string;
  enabled: boolean;
  intervalSeconds?: number;
  activeFile: string | null;
  stopped?: boolean;
}

const MAX_FRAME_WIDTH = 1024;
const JPEG_QUALITY = 0.65;
const DEFAULT_INTERVAL_SECONDS = 30;
const MIN_INTERVAL_SECONDS = 10;

async function waitForVideoReady(video: HTMLVideoElement): Promise<boolean> {
  if (video.videoWidth > 0 && video.videoHeight > 0) {
    return true;
  }

  return new Promise<boolean>((resolve) => {
    let settled = false;
    const finish = (ok: boolean) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timeoutId);
      video.removeEventListener("loadedmetadata", onReady);
      video.removeEventListener("loadeddata", onReady);
      resolve(ok);
    };
    const onReady = () => {
      if (video.videoWidth > 0 && video.videoHeight > 0) {
        finish(true);
      }
    };
    const timeoutId = window.setTimeout(() => {
      finish(video.videoWidth > 0 && video.videoHeight > 0);
    }, 2500);

    video.addEventListener("loadedmetadata", onReady);
    video.addEventListener("loadeddata", onReady);
  });
}

export const ScreenObserverControl: React.FC<ScreenObserverControlProps> = ({
  sessionId,
  enabled,
  intervalSeconds = DEFAULT_INTERVAL_SECONDS,
  activeFile,
  stopped = false
}) => {
  const [sharing, setSharing] = useState(false);
  const [starting, setStarting] = useState(false);
  const [frameCount, setFrameCount] = useState(0);
  const [lastCapturedAt, setLastCapturedAt] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState<string | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const timerRef = useRef<number | null>(null);
  const capturingRef = useRef(false);
  const mountedRef = useRef(true);
  const activeFileRef = useRef<string | null>(activeFile);

  activeFileRef.current = activeFile;

  const effectiveIntervalSec = Math.max(
    MIN_INTERVAL_SECONDS,
    Math.round(intervalSeconds || DEFAULT_INTERVAL_SECONDS)
  );

  const stopScreenShare = useCallback((note?: string | null) => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }

    const stream = streamRef.current;
    if (stream) {
      for (const track of stream.getTracks()) {
        track.onended = null;
        try {
          track.stop();
        } catch {
          // Ignore track teardown errors
        }
      }
      streamRef.current = null;
    }

    const video = videoRef.current;
    if (video) {
      try {
        video.pause();
        video.srcObject = null;
      } catch {
        // Ignore video teardown errors
      }
      videoRef.current = null;
    }

    capturingRef.current = false;

    if (mountedRef.current) {
      setSharing(false);
      setStarting(false);
      if (note !== undefined) {
        setStatusNote(note);
      }
    }
  }, []);

  const captureAndUploadFrame = useCallback(async () => {
    if (!mountedRef.current || capturingRef.current || stopped) return;
    const stream = streamRef.current;
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!stream || !video || !canvas) return;

    const liveVideoTrack = stream.getVideoTracks().find((t) => t.readyState === "live");
    if (!liveVideoTrack) {
      stopScreenShare("Screen sharing paused");
      return;
    }

    capturingRef.current = true;
    try {
      const ready = await waitForVideoReady(video);
      if (!ready || !mountedRef.current || !streamRef.current) return;

      const srcW = video.videoWidth;
      const srcH = video.videoHeight;
      if (!srcW || !srcH) return;

      const scale = srcW > MAX_FRAME_WIDTH ? MAX_FRAME_WIDTH / srcW : 1;
      const targetW = Math.max(1, Math.round(srcW * scale));
      const targetH = Math.max(1, Math.round(srcH * scale));

      canvas.width = targetW;
      canvas.height = targetH;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      ctx.drawImage(video, 0, 0, targetW, targetH);

      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob((b) => resolve(b), "image/jpeg", JPEG_QUALITY)
      );
      if (!blob || !mountedRef.current) return;

      const res = await sendScreenObservation(sessionId, {
        frame: blob,
        source: "SCREEN_CAPTURE",
        active_file: activeFileRef.current
      });

      if (mountedRef.current) {
        setFrameCount((c) => c + 1);
        setLastCapturedAt(res.captured_at);
        setStatusNote(null);
      }
    } catch (err) {
      console.warn("Screen keyframe upload skipped:", err);
    } finally {
      capturingRef.current = false;
    }
  }, [sessionId, stopped, stopScreenShare]);

  const handleStartSharing = async () => {
    if (!enabled || stopped || starting || sharing) return;

    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getDisplayMedia !== "function") {
      setStatusNote("Screen share unsupported");
      return;
    }

    setStarting(true);
    setStatusNote(null);

    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 1 }
      });

      if (!mountedRef.current || stopped) {
        for (const track of stream.getTracks()) {
          track.stop();
        }
        return;
      }

      const video = document.createElement("video");
      video.muted = true;
      video.playsInline = true;
      video.srcObject = stream;

      streamRef.current = stream;
      videoRef.current = video;

      const videoTrack = stream.getVideoTracks()[0];
      if (videoTrack) {
        videoTrack.onended = () => {
          stopScreenShare(null);
        };
      }

      try {
        await video.play();
      } catch {
        // Browsers may still decode frames once metadata loads
      }

      if (!mountedRef.current || stopped) {
        stopScreenShare(null);
        return;
      }

      setSharing(true);
      setStarting(false);

      // Capture an initial keyframe immediately upon explicit consent
      void captureAndUploadFrame();

      timerRef.current = window.setInterval(() => {
        void captureAndUploadFrame();
      }, effectiveIntervalSec * 1000);
    } catch (err) {
      stopScreenShare(null);
      if (mountedRef.current) {
        const isDenied =
          err instanceof DOMException &&
          (err.name === "NotAllowedError" || err.name === "AbortError");
        setStatusNote(isDenied ? "Permission declined" : "Screen share unavailable");
      }
    }
  };

  // Visibility & tab-focus telemetry remains active even when screen capture is paused
  useEffect(() => {
    if (!enabled || stopped) return;

    const handleVisibilityChange = () => {
      if (!mountedRef.current) return;
      void sendScreenObservation(sessionId, {
        source: "VISIBILITY_EVENT",
        visibility_state: document.visibilityState,
        active_file: activeFileRef.current
      }).catch((err) => {
        console.warn("Visibility event reporting skipped:", err);
      });
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, [enabled, sessionId, stopped]);

  // Stop active capture if session is submitting/stopped or feature disabled
  useEffect(() => {
    if (stopped || !enabled) {
      stopScreenShare(null);
    }
  }, [enabled, stopped, stopScreenShare]);

  // Unmount cleanup
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopScreenShare();
    };
  }, [stopScreenShare]);

  if (!enabled) return null;

  const tooltipText = sharing
    ? `Screen Active · ${frameCount} ${frameCount === 1 ? "frame" : "frames"} captured (every ${effectiveIntervalSec}s)${
        lastCapturedAt ? ` · Last: ${new Date(lastCapturedAt).toLocaleTimeString()}` : ""
      }`
    : "Share your screen with explicit consent for periodic workspace keyframes";

  return (
    <div className="flex items-center gap-1.5 shrink-0">
      <canvas ref={canvasRef} className="hidden" aria-hidden="true" />

      {sharing ? (
        <>
          <span
            title={tooltipText}
            className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200/90 text-emerald-700 text-[11px] font-medium inline-flex items-center gap-1.5 select-none"
          >
            <span className="relative flex h-2 w-2 shrink-0">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
            </span>
            <span>Screen Active</span>
          </span>

          <button
            type="button"
            onClick={() => stopScreenShare(null)}
            title="Pause screen sharing"
            className="px-2 py-0.5 rounded-md border border-slate-200 bg-white hover:bg-slate-100 text-slate-600 hover:text-slate-900 text-[11px] font-medium inline-flex items-center gap-1 transition"
          >
            <MonitorOff className="w-3 h-3" />
            <span>Pause</span>
          </button>
        </>
      ) : (
        <>
          <button
            type="button"
            onClick={handleStartSharing}
            disabled={starting || stopped}
            title={tooltipText}
            className="px-2.5 py-0.5 rounded-md border border-slate-200 bg-white hover:bg-slate-50 hover:border-slate-300 disabled:opacity-50 text-slate-700 text-[11px] font-medium inline-flex items-center gap-1.5 transition"
          >
            <Monitor className="w-3 h-3 text-indigo-600" />
            <span>{starting ? "Requesting..." : "Share Screen"}</span>
          </button>

          {statusNote && (
            <span
              title={statusNote}
              className="text-[10px] text-slate-400 hidden sm:inline truncate max-w-[140px]"
            >
              {statusNote}
            </span>
          )}
        </>
      )}
    </div>
  );
};
