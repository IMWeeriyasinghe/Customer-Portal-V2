"use client";

import { msalInstance, startInteractiveSignIn } from "@/lib/msal";

export function SignInButton() {
  return (
    <button
      type="button"
      onClick={() => void startInteractiveSignIn()}
      disabled={!msalInstance}
      className="rounded-md px-4 py-2 font-medium text-white disabled:opacity-40"
      style={{ background: "var(--dt-gradient-brand)" }}
    >
      Sign in with Microsoft
    </button>
  );
}
