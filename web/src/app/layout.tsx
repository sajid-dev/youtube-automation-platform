import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { MotionProvider } from "@/components/motion";
import { Nav } from "@/components/nav";
import { SignOut } from "@/components/sign-out";
import { ThemeToggle } from "@/components/theme-toggle";
import { currentSession } from "@/server/auth";

import "./globals.css";

// Every page is rendered per request: the CSP nonce (src/proxy.ts) and the session differ each time,
// and status pages must never be served from a cache.
export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: { default: "YouTube Automation", template: "%s · YouTube Automation" },
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, colorScheme: "light dark" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  const signedIn = (await currentSession()) !== null;
  return (
    <html lang="en">
      <body className={signedIn ? "app" : "app signed-out"}>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <MotionProvider>
          {signedIn ? (
            <aside className="sidebar">
              <div className="brand"><span className="brand-mark" aria-hidden="true" />YouTube Automation</div>
              <Nav />
              <div className="sidebar-end">
                <ThemeToggle />
                <SignOut />
              </div>
            </aside>
          ) : null}
          <main id="main" tabIndex={-1}>
            {children}
          </main>
        </MotionProvider>
      </body>
    </html>
  );
}
