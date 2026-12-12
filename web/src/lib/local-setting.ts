"use client";

import { useSyncExternalStore } from "react";

// A value kept in this browser's localStorage, read without setState-in-effect and safe for server
// rendering (the server and the first client render use `fallback`).
const EVENT = "local-setting";

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(EVENT, onChange);
  };
}

export function useLocalSetting(key: string, fallback: string): string {
  return useSyncExternalStore(subscribe, () => window.localStorage.getItem(key) ?? fallback, () => fallback);
}

export function setLocalSetting(key: string, value: string | null): void {
  if (value === null) window.localStorage.removeItem(key);
  else window.localStorage.setItem(key, value);
  window.dispatchEvent(new Event(EVENT));
}
