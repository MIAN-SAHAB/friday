// Native file/folder pickers. In the desktop app (Electron) the preload script exposes
// window.fridayDesktop; in a normal browser the backend opens Windows' own dialog instead.
import { api } from "./api";

export interface DesktopBridge {
  isDesktop: true;
  pick: (kind: "folder" | "files") => Promise<string[]>;
  window?: (action: "minimize" | "toggle-maximize" | "close") => Promise<boolean>;
  onMaximized?: (cb: (maximized: boolean) => void) => () => void;
}

declare global {
  interface Window {
    fridayDesktop?: DesktopBridge;
  }
}

export const isDesktop = () => !!window.fridayDesktop?.isDesktop;

export async function pickPaths(kind: "folder" | "files"): Promise<string[]> {
  if (window.fridayDesktop) return window.fridayDesktop.pick(kind);
  return (await api.pick(kind)).paths;
}
