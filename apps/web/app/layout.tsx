import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Geist, Geist_Mono, Quicksand } from "next/font/google";
import "./globals.css";
import { Footer } from "@/components/Footer";
import { AuthProvider } from "@/components/AuthProvider";
import { DevModeBanner } from "@/components/DevModeBanner";
import { AppShell } from "@/components/shell/AppShell";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

// Rounded geometric sans matching the "dijital team" wordmark's own
// typeface (circular counters, single-story a, soft terminals) - used
// only for the "Customer Portal" lockup text beside the real logo image
// so the two visually belong to one considered brand mark instead of
// clashing with the app's default UI font.
const quicksand = Quicksand({
  variable: "--font-quicksand",
  subsets: ["latin"],
  weight: ["500", "600", "700"],
});

export const metadata: Metadata = {
  title: "Diji Customer Portal",
  description: "Dijital Team customer portal",
  icons: {
    icon: [
      { url: "/favicon-16.png", sizes: "16x16", type: "image/png" },
      { url: "/favicon-32.png", sizes: "32x32", type: "image/png" },
      { url: "/favicon-48.png", sizes: "48x48", type: "image/png" },
      { url: "/dijital-team-favicon-96x96.png", sizes: "96x96", type: "image/png" },
    ],
    shortcut: ["/favicon-32.png"],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} ${quicksand.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <AuthProvider>
          <DevModeBanner />
          <AppShell>{children}</AppShell>
          <Footer />
        </AuthProvider>
      </body>
    </html>
  );
}
