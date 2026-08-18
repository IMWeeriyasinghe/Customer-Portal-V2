"use client";

import { MsalProvider } from "@azure/msal-react";
import { msalInstance } from "@/lib/msal";
import { isEntraConfigured } from "@/lib/config";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  if (!isEntraConfigured() || !msalInstance) {
    // Fails closed: no Entra app registration configured yet (FLOW.md §17,
    // an external prerequisite) — render children without MSAL context so
    // pages can show a clear "sign-in not configured" state instead of
    // crashing, but no page ever treats this as "signed in".
    return <>{children}</>;
  }

  return <MsalProvider instance={msalInstance}>{children}</MsalProvider>;
}
