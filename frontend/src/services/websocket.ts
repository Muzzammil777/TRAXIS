type MessageHandler = (data: any) => void;

class RealtimeSocket {
  private url: string;
  private socket: WebSocket | null = null;
  private listeners: Set<MessageHandler> = new Set();
  private reconnectInterval = 3000;
  private isIntentionalClose = false;

  constructor(channel: string) {
    this.url = `ws://localhost:8000/ws/${channel}`;
    this.connect();
  }

  private connect() {
    try {
      this.socket = new WebSocket(this.url);

      this.socket.onopen = () => {
        // Connected
      };

      this.socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data);
          this.listeners.forEach((cb) => cb(parsed));
        } catch (err) {
          // Ignore parse errors
        }
      };

      this.socket.onclose = () => {
        if (!this.isIntentionalClose) {
          setTimeout(() => this.connect(), this.reconnectInterval);
        }
      };

      this.socket.onerror = () => {
        this.socket?.close();
      };
    } catch (e) {
      setTimeout(() => this.connect(), this.reconnectInterval);
    }
  }

  public subscribe(handler: MessageHandler) {
    this.listeners.add(handler);
    return () => {
      this.listeners.delete(handler);
    };
  }

  public close() {
    this.isIntentionalClose = true;
    this.socket?.close();
  }
}

export const detectionsSocket = new RealtimeSocket('detections');
export const alertsSocket = new RealtimeSocket('alerts');
