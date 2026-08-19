"use client";

import { AuthContextProvider } from "@/lib/AuthContext";
import { MeProvider } from "@/lib/MeContext";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  return (
    <AuthContextProvider>
      <MeProvider>{children}</MeProvider>
    </AuthContextProvider>
  );
}
