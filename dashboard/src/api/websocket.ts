const WS_BASE = `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}`;

export type WsMessageHandler = (data: unknown) => void;

export class PulseTraceWS {
  private ws: WebSocket | null = null;
  private url = "";
  private handler: WsMessageHandler = () => void 0;
  private backoffMs = 1000;
  private readonly maxBackoffMs = 30_000;
  private stopped = false;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;

  connect(path: string, onMessage: WsMessageHandler, apiKey?: string): void {
    let fullPath = path;
    if (apiKey) {
      const sep = path.includes("?") ? "&" : "?";
      fullPath = `${path}${sep}api_key=${encodeURIComponent(apiKey)}`;
    }
    this.url = `${WS_BASE}${fullPath}`;
    this.handler = onMessage;
    this.stopped = false;
    this.backoffMs = 1000;
    this._open();
  }

  private _open(): void {
    if (this.stopped) return;
    this.ws = new WebSocket(this.url);

    this.ws.onmessage = (ev) => {
      try {
        this.handler(JSON.parse(ev.data as string));
      } catch {
        this.handler(ev.data);
      }
    };

    this.ws.onclose = () => {
      if (!this.stopped) this._scheduleReconnect();
    };

    this.ws.onerror = () => {
      this.ws?.close();
    };

    this.ws.onopen = () => {
      this.backoffMs = 1000;
    };
  }

  private _scheduleReconnect(): void {
    this.reconnectTimer = setTimeout(() => {
      this.backoffMs = Math.min(this.backoffMs * 2, this.maxBackoffMs);
      this._open();
    }, this.backoffMs);
  }

  disconnect(): void {
    this.stopped = true;
    if (this.reconnectTimer != null) clearTimeout(this.reconnectTimer);
    this.ws?.close();
    this.ws = null;
  }
}

// Singleton instances keyed by WS path
const pool = new Map<string, PulseTraceWS>();

export function getWS(path: string): PulseTraceWS {
  if (!pool.has(path)) pool.set(path, new PulseTraceWS());
  return pool.get(path)!;
}
