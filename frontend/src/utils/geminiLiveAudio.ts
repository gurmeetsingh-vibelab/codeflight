/**
 * Ultra-low-latency browser audio engine for Real-Time Gemini Live (`gemini-4-live`):
 * 1. `GeminiLiveAudioPlayer`: Plays incoming 24kHz 16-bit PCM binary chunks gaplessly
 *    with <5ms instant flush on voice barge-in and live RMS output amplitude metering.
 * 2. `GeminiLiveMicStreamer`: Captures hardware-AEC microphone audio, downsamples cleanly
 *    to 16kHz 16-bit signed PCM (~64ms frames) via AudioWorklet (with ScriptProcessor
 *    fallback), and reports live RMS mic amplitude for voice-reactive equalizer bars.
 */

export interface LiveAudioPlayerCallbacks {
  onPlayingChange?: (playing: boolean) => void;
  onLevel?: (level: number) => void;
}

export class GeminiLiveAudioPlayer {
  private ctx: AudioContext | null = null;
  private gainNode: GainNode | null = null;
  private nextStartTime = 0;
  private activeSources = new Set<AudioBufferSourceNode>();
  private playing = false;
  private muted = false;
  private readonly callbacks: LiveAudioPlayerCallbacks;

  constructor(callbacks: LiveAudioPlayerCallbacks = {}) {
    this.callbacks = callbacks;
  }

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AudioCtx();
      this.gainNode = this.ctx.createGain();
      this.gainNode.gain.value = this.muted ? 0 : 1;
      this.gainNode.connect(this.ctx.destination);
    }
    return this.ctx;
  }

  /** Attempt to resume AudioContext; returns true if unlocked and running. */
  async ensureResumed(): Promise<boolean> {
    try {
      const ctx = this.ensureContext();
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
      return ctx.state === "running";
    } catch {
      return false;
    }
  }

  isRunning(): boolean {
    return this.ctx?.state === "running";
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    if (this.gainNode && this.ctx) {
      this.gainNode.gain.setValueAtTime(muted ? 0 : 1, this.ctx.currentTime);
    }
  }

  /** Schedule a 16-bit signed Little-Endian PCM mono chunk for gapless playback. */
  enqueuePcm16(buffer: ArrayBuffer, sampleRate = 24000): void {
    if (buffer.byteLength < 2) return;
    const ctx = this.ensureContext();
    if (!this.gainNode) return;

    // If autoplay suspended the context, still try resuming silently
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => {});
    }

    const sampleCount = Math.floor(buffer.byteLength / 2);
    const view = new DataView(buffer);
    const floatData = new Float32Array(sampleCount);

    let sumSq = 0;
    for (let i = 0; i < sampleCount; i += 1) {
      const s = view.getInt16(i * 2, true) / 32768;
      floatData[i] = s;
      sumSq += s * s;
    }

    const rms = Math.min(1, Math.sqrt(sumSq / sampleCount) * 3.8);
    if (!this.muted) {
      this.callbacks.onLevel?.(rms);
    }

    const audioBuffer = ctx.createBuffer(1, sampleCount, sampleRate);
    audioBuffer.copyToChannel(floatData, 0);

    const source = ctx.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(this.gainNode);

    const now = ctx.currentTime;
    const startAt = Math.max(now + 0.015, this.nextStartTime);
    this.nextStartTime = startAt + audioBuffer.duration;

    this.activeSources.add(source);
    if (!this.playing) {
      this.playing = true;
      this.callbacks.onPlayingChange?.(true);
    }

    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this.playing = false;
        this.callbacks.onLevel?.(0);
        this.callbacks.onPlayingChange?.(false);
      }
    };

    try {
      source.start(startAt);
    } catch {
      this.activeSources.delete(source);
    }
  }

  /** Instant (<5ms) playback flush when Gemini reports user voice barge-in (`interrupted`). */
  flush(): void {
    for (const src of this.activeSources) {
      src.onended = null;
      try {
        src.stop();
      } catch {
        // Ignore already-stopped source
      }
      try {
        src.disconnect();
      } catch {
        // Ignore disconnect error
      }
    }
    this.activeSources.clear();
    this.nextStartTime = 0;
    if (this.playing) {
      this.playing = false;
      this.callbacks.onLevel?.(0);
      this.callbacks.onPlayingChange?.(false);
    }
  }

  close(): void {
    this.flush();
    if (this.ctx) {
      const toClose = this.ctx;
      this.ctx = null;
      this.gainNode = null;
      void toClose.close().catch(() => {});
    }
  }
}

const PCM16_WORKLET_SOURCE = `
class Pcm16DownsampleProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.targetRate = (options.processorOptions && options.processorOptions.targetRate) || 16000;
    this.ratio = sampleRate / this.targetRate;
    this.phase = 0;
    this.outBuffer = new Int16Array(1024);
    this.outIndex = 0;
    this.sumSq = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) return true;
    const channel = input[0];
    const len = channel.length;

    while (this.phase < len) {
      const idx = Math.floor(this.phase);
      const frac = this.phase - idx;
      const s0 = channel[idx];
      const s1 = idx + 1 < len ? channel[idx + 1] : s0;
      const sample = Math.max(-1, Math.min(1, s0 + (s1 - s0) * frac));
      this.sumSq += sample * sample;
      this.outBuffer[this.outIndex++] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;

      if (this.outIndex >= this.outBuffer.length) {
        const copy = new Int16Array(this.outBuffer);
        const rms = Math.min(1, Math.sqrt(this.sumSq / this.outBuffer.length) * 4.5);
        this.port.postMessage({ pcm: copy.buffer, rms }, [copy.buffer]);
        this.outIndex = 0;
        this.sumSq = 0;
      }
      this.phase += this.ratio;
    }
    this.phase -= len;
    return true;
  }
}
registerProcessor("codeflight-pcm16-processor", Pcm16DownsampleProcessor);
`;

export interface LiveMicStreamerCallbacks {
  onPcmChunk: (pcm16Buffer: ArrayBuffer) => void;
  onLevel?: (level: number) => void;
}

export class GeminiLiveMicStreamer {
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private scriptNode: ScriptProcessorNode | null = null;
  private silentGain: GainNode | null = null;
  private workletBlobUrl: string | null = null;
  private muted = false;
  private active = false;
  private readonly callbacks: LiveMicStreamerCallbacks;

  constructor(callbacks: LiveMicStreamerCallbacks) {
    this.callbacks = callbacks;
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    if (muted) {
      this.callbacks.onLevel?.(0);
    }
  }

  isActive(): boolean {
    return this.active;
  }

  async start(): Promise<void> {
    if (this.active) return;
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") {
      throw new Error("Microphone capture is unsupported in this browser.");
    }

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1
      }
    });

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new AudioCtx();
    if (ctx.state === "suspended") {
      await ctx.resume();
    }

    const source = ctx.createMediaStreamSource(stream);
    const silentGain = ctx.createGain();
    silentGain.gain.value = 0;
    silentGain.connect(ctx.destination);

    this.stream = stream;
    this.ctx = ctx;
    this.sourceNode = source;
    this.silentGain = silentGain;

    if (ctx.audioWorklet && typeof AudioWorkletNode !== "undefined") {
      try {
        const blob = new Blob([PCM16_WORKLET_SOURCE], { type: "application/javascript" });
        const url = URL.createObjectURL(blob);
        this.workletBlobUrl = url;
        await ctx.audioWorklet.addModule(url);

        const node = new AudioWorkletNode(ctx, "codeflight-pcm16-processor", {
          processorOptions: { targetRate: 16000 }
        });
        node.port.onmessage = (ev: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => {
          if (!this.active || this.muted) return;
          if (ev.data?.pcm) {
            this.callbacks.onLevel?.(ev.data.rms ?? 0);
            this.callbacks.onPcmChunk(ev.data.pcm);
          }
        };
        source.connect(node);
        node.connect(silentGain);
        this.workletNode = node;
        this.active = true;
        return;
      } catch {
        // Cleanly fall through to ScriptProcessorNode fallback
      }
    }

    // Fallback for environments where Blob AudioWorklet is restricted
    const bufferSize = 2048;
    const scriptNode = ctx.createScriptProcessor(bufferSize, 1, 1);
    const ratio = ctx.sampleRate / 16000;
    scriptNode.onaudioprocess = (event: AudioProcessingEvent) => {
      if (!this.active || this.muted) return;
      const input = event.inputBuffer.getChannelData(0);
      const outLen = Math.max(1, Math.floor(input.length / ratio));
      const pcm = new Int16Array(outLen);
      let sumSq = 0;
      for (let i = 0; i < outLen; i += 1) {
        const srcIdx = Math.min(input.length - 1, Math.floor(i * ratio));
        const s = Math.max(-1, Math.min(1, input[srcIdx]));
        sumSq += s * s;
        pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      this.callbacks.onLevel?.(Math.min(1, Math.sqrt(sumSq / outLen) * 4.5));
      this.callbacks.onPcmChunk(pcm.buffer);
    };
    source.connect(scriptNode);
    scriptNode.connect(silentGain);
    this.scriptNode = scriptNode;
    this.active = true;
  }

  stop(): void {
    this.active = false;
    this.callbacks.onLevel?.(0);

    if (this.workletNode) {
      this.workletNode.port.onmessage = null;
      try {
        this.workletNode.disconnect();
      } catch {
        // Ignore disconnect error
      }
      this.workletNode = null;
    }
    if (this.scriptNode) {
      this.scriptNode.onaudioprocess = null;
      try {
        this.scriptNode.disconnect();
      } catch {
        // Ignore disconnect error
      }
      this.scriptNode = null;
    }
    if (this.sourceNode) {
      try {
        this.sourceNode.disconnect();
      } catch {
        // Ignore disconnect error
      }
      this.sourceNode = null;
    }
    if (this.silentGain) {
      try {
        this.silentGain.disconnect();
      } catch {
        // Ignore disconnect error
      }
      this.silentGain = null;
    }
    if (this.workletBlobUrl) {
      URL.revokeObjectURL(this.workletBlobUrl);
      this.workletBlobUrl = null;
    }
    if (this.ctx) {
      const toClose = this.ctx;
      this.ctx = null;
      void toClose.close().catch(() => {});
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop error
        }
      }
      this.stream = null;
    }
  }
}

export function buildVoiceLiveWsUrl(
  sessionId: string,
  mode: "onboarding" | "checkin" | "resume"
): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/voice-live/${encodeURIComponent(
    sessionId
  )}?mode=${mode}`;
}

export function buildVoiceVivaLiveWsUrl(sessionId: string): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/voice-viva-live/${encodeURIComponent(
    sessionId
  )}`;
}
