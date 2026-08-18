"use client";

import { useMsal } from "@azure/msal-react";
import { loginRequest } from "@/lib/msal";

export function SignInButton() {
  const { instance } = useMsal();

  return (
    <button
      type="button"
      onClick={() => instance.loginRedirect(loginRequest)}
      className="rounded-md px-4 py-2 font-medium text-white"
      style={{ background: "var(--dt-gradient-brand)" }}
    >
      Sign in with Microsoft
    </button>
  );
}
