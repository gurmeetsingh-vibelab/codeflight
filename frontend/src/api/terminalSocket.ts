/** Resilient WebSocket client with exponential backoff & scrollback replay for xterm.js. */

export type TerminalStatus = "connecting" | "connected" | "reconnecting" | "closed";

export class TerminalSocketClient {
  private ws: WebSocket | null = null;
  private retryMs = 500;
  private intentionallyClosed = false;
  private pingTimer: number | null = null;
  private reconnectTimer: number | null = null;

  constructor(
    private readonly sessionId: string,
    private readonly onData: (chunk: string) => void,
    private readonly onStatus: (status: TerminalStatus) => void,
    private readonly wsPath?: string
  ) {}

  connect(): void {
    this.intentionallyClosed = false;
    this.openSocket();
  }

  private openSocket(): void {
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const rawPath = this.wsPath ?? `/ws/terminal/${encodeURIComponent(this.sessionId)}`;
    const normalizedPath = rawPath.startsWith("/") ? rawPath : `/${rawPath}`;
    const url = `${protocol}//${window.location.host}${normalizedPath}`;
    this.onStatus(this.retryMs === 500 ? "connecting" : "reconnecting");

    const ws = new WebSocket(url);
    this.ws = ws;

    ws.onopen = () => {
      this.retryMs = 500;
      this.onStatus("connected");
      this.pingTimer = window.setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 25000);
    };

    ws.onmessage = (evt) => {
      try {
        const frame = JSON.parse(String(evt.data)) as { type: string; data?: string };
        if ((frame.type === "output" || frame.type === "replay") && frame.data) {
          this.onData(frame.data);
        }
      } catch {
        // Ignore malformed frames
      }
    };

    ws.onclose = (evt) => {
      if (this.pingTimer !== null) {
        window.clearInterval(this.pingTimer);
        this.pingTimer = null;
      }
      if (!this.intentionallyClosed && evt.code !== 4004 && evt.code !== 4404) {
        this.onStatus("reconnecting");
        this.reconnectTimer = window.setTimeout(() => this.openSocket(), this.retryMs);
        this.retryMs = Math.min(this.retryMs * 2, 8000);
      } else {
        this.onStatus("closed");
      }
    };
  }

  sendInput(data: string): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "input", data }));
    }
  }

  resize(cols: number, rows: number): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "resize", cols, rows }));
    }
  }

  close(): void {
    this.intentionallyClosed = true;
    if (this.pingTimer !== null) {
      window.clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.ws?.close();
  }
}
