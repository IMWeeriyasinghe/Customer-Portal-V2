"use client";

const STORAGE_KEY = "dev-identity-email";

export function getStoredDevIdentity(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(STORAGE_KEY);
}

export function setStoredDevIdentity(email: string | null): void {
  if (typeof window === "undefined") return;
  if (email) {
    window.sessionStorage.setItem(STORAGE_KEY, email);
  } else {
    window.sessionStorage.removeItem(STORAGE_KEY);
  }
}
