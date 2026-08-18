import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Standalone output for a minimal, self-contained Docker image
  // (apps/web/Dockerfile copies .next/standalone rather than node_modules).
  output: "standalone",
};

export default nextConfig;
