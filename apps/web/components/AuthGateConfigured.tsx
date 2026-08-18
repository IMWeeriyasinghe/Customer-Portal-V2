"use client";

import { useIsAuthenticated } from "@azure/msal-react";
import { SignInButton } from "./SignInButton";

export function AuthGateConfigured({ children }: { children: React.ReactNode }) {
  const isAuthenticated = useIsAuthenticated();

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-md px-6 py-16 text-center">
        <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Sign in required
        </h1>
        <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Sign in with your Dijital Team Microsoft account to continue.
        </p>
        <div className="mt-6 flex justify-center">
          <SignInButton />
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
