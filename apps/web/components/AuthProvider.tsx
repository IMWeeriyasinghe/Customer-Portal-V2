"use client";

import { AuthContextProvider } from "@/lib/AuthContext";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  return <AuthContextProvider>{children}</AuthContextProvider>;
}
