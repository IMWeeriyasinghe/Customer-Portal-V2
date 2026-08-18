"use client";

import { loginRequest, msalInstance } from "@/lib/msal";

export function SignInButton() {
  return (
    <button
      type="button"
      onClick={() => msalInstance?.loginRedirect(loginRequest)}
      disabled={!msalInstance}
      className="rounded-md px-4 py-2 font-medium text-white disabled:opacity-40"
      style={{ background: "var(--dt-gradient-brand)" }}
    >
      Sign in with Microsoft
    </button>
  );
}
