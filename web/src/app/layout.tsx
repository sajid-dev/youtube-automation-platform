import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import type { ReactNode } from "react";

import { Brand } from "@/components/brand";
import { MotionProvider } from "@/components/motion";
import { Nav } from "@/components/nav";
import { SignOut } from "@/components/sign-out";
import { ThemeToggle } from "@/components/theme-toggle";
import { TopBar } from "@/components/top-bar";
import { UserMenu } from "@/components/user-menu";
import { ViewerProvider } from "@/components/viewer";
import { currentViewer } from "@/server/auth";

import "./globals.css";

// Every page is rendered per request: the CSP nonce (src/proxy.ts) and the session differ each time,
// and status pages must never be served from a cache.
export const dynamic = "force-dynamic";

// The theme's fonts. next/font downloads them at build time and serves them from this app (CSP font-src 'self').
const sans = Geist({ subsets: ["latin"], variable: "--font-geist", display: "swap" });
const mono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono", display: "swap" });

export const metadata: Metadata = {
  title: { default: "YouTube Automation", template: "%s · YouTube Automation" },
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, colorScheme: "light dark" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // The proxy already refused a session whose account is disabled or gone; null here means signed out.
  const viewer = await currentViewer().catch(() => null);
  const signedIn = viewer !== null;
  return (
    // Signed in on wide screens the page panel is the only scroll area: the window itself is locked (no
    // rubber-band bounce exposing the background behind the panel) and shows the sidebar colour.
    <html lang="en" className={`${sans.variable} ${mono.variable}${signedIn ? " lg:h-dvh lg:overflow-hidden lg:overscroll-none lg:bg-sidebar" : ""}`}>
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <MotionProvider>
          <ViewerProvider viewer={viewer}>
          {viewer ? (
            <div className="bg-sidebar lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]">
              <aside className="sidebar">
                <div className="flex items-center justify-between gap-2 lg:block">
                  <Brand />
                  <div className="flex items-center gap-1 lg:hidden">
                    <ThemeToggle compact />
                    <SignOut compact />
                  </div>
                </div>
                <Nav />
                <div className="mt-auto hidden lg:block">
                  <UserMenu viewer={viewer} />
                </div>
              </aside>
              <div className="min-w-0 lg:h-dvh lg:py-2 lg:pr-2">
                {/* relative: absolutely positioned content (sr-only labels) is placed in this scroll area, not
                    against the document, where it would make the window scroll past the panel. */}
                <div className="relative flex min-h-dvh flex-col bg-background lg:h-full lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain lg:rounded-xl lg:border lg:shadow-xs">
                  <TopBar />
                  <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
                    <div className="mx-auto w-full max-w-7xl">{children}</div>
                  </main>
                </div>
              </div>
            </div>
          ) : (
            <main id="main" tabIndex={-1} className="grid min-h-dvh place-items-center p-6">
              {children}
            </main>
          )}
          </ViewerProvider>
        </MotionProvider>
      </body>
    </html>
  );
}
