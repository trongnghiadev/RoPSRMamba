import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark" | "system";
export const THEMES: Record<Theme, string> = { light: "Nền sáng", dark: "Nền tối", system: "Theo máy" };

const KEY = "rop.theme";          // index.html đọc cùng khóa này trước khi vẽ trang
const dark = () => window.matchMedia?.("(prefers-color-scheme: dark)");
const listeners = new Set<() => void>();

function read(): Theme {
  try {
    const t = localStorage.getItem(KEY);
    return t === "light" || t === "dark" ? t : "system";
  } catch {
    return "system";
  }
}

let now: Theme | undefined;
const current = () => (now ??= read());

const paint = () => document.documentElement.classList.toggle("dark", current() === "dark" || (current() === "system" && !!dark()?.matches));

export function setTheme(t: Theme) {
  now = t;
  try { localStorage.setItem(KEY, t); } catch { /* không lưu được thì chỉ đổi tới khi đóng trang */ }
  paint();
  listeners.forEach((f) => f());
}

export const useTheme = () => useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, current);

/** Gọi một lần khi mở trang: máy đổi sáng tối thì trang đổi theo. */
export function followSystem() {
  paint();
  dark()?.addEventListener("change", paint);
}
