import { useFriday } from "../store/useFriday";
import { parseServerEvent, type ClientMessage } from "./protocol";

let socket: WebSocket | null = null;
let retryMs = 500;

export function connect(): void {
  const { setConnection, apply } = useFriday.getState();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  setConnection("connecting");
  socket = new WebSocket(`${proto}://${location.host}/ws`);

  socket.onopen = () => {
    retryMs = 500;
    setConnection("open");
  };
  socket.onmessage = (e) => {
    const ev = parseServerEvent(e.data);
    if (ev) apply(ev);
  };
  socket.onclose = () => {
    setConnection("closed");
    // Backend restarts are normal during development: reconnect with backoff.
    setTimeout(connect, retryMs);
    retryMs = Math.min(retryMs * 2, 8000);
  };
}

export function send(msg: ClientMessage): void {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(msg));
}
