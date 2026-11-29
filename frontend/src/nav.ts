// Page navigation (no router library): the current page lives in the store and the URL hash,
// so Back/Forward work in the browser and the desktop app.
import { useFriday } from "./store/useFriday";

export const PAGES = ["chat", "calendar", "tasks", "memory", "system", "settings"] as const;
export type Page = (typeof PAGES)[number];

export const PAGE_LABEL: Record<Page, string> = {
  chat: "Chat", calendar: "Calendar", tasks: "Tasks", memory: "Memory", system: "System",
  settings: "Settings",
};

function fromHash(): Page {
  const h = location.hash.replace(/^#\/?/, "") as Page;
  return PAGES.includes(h) ? h : "chat";
}

export function go(page: Page): void {
  if (fromHash() !== page) location.hash = page === "chat" ? "" : `/${page}`;
  useFriday.setState({ page });
}

export function initNav(): void {
  useFriday.setState({ page: fromHash() });
  window.addEventListener("hashchange", () => useFriday.setState({ page: fromHash() }));
}
