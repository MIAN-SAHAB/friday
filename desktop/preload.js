// The only bridge between the HUD page and the desktop: native pickers that return real paths.
// The page still can't read files itself; it sends the chosen paths to Friday's backend, which
// asks you to trust them first.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fridayDesktop", {
  isDesktop: true,
  pick: (kind) => ipcRenderer.invoke("pick", kind === "folder" ? "folder" : "files"),
  // Custom title bar buttons. Returns whether the window is now maximized.
  window: (action) => ipcRenderer.invoke("window",
    ["minimize", "toggle-maximize", "close"].includes(action) ? action : "noop"),
  // App updates: {state, version, available, percent, error}; "check" | "install" | "status".
  update: (action) => ipcRenderer.invoke("update", ["check", "install"].includes(action) ? action : "status"),
  onUpdate: (cb) => {
    const h = (_e, v) => cb(v);
    ipcRenderer.on("update:status", h);
    return () => ipcRenderer.removeListener("update:status", h);
  },
  onMaximized: (cb) => {
    const h = (_e, v) => cb(Boolean(v));
    ipcRenderer.on("window:maximized", h);
    return () => ipcRenderer.removeListener("window:maximized", h);
  },
});
