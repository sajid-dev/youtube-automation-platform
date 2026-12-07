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
import { currentSession } from "@/server/auth";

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
  const signedIn = (await currentSession()) !== null;
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <MotionProvider>
          {signedIn ? (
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
                  <UserMenu />
                </div>
              </aside>
              <div className="min-w-0 lg:h-dvh lg:py-2 lg:pr-2">
                <div className="flex min-h-dvh flex-col bg-background lg:h-full lg:min-h-0 lg:overflow-y-auto lg:rounded-xl lg:border lg:shadow-xs">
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
        </MotionProvider>
      </body>
    </html>
  );
}
