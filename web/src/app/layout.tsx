import type { Metadata } from "next";
import type { ReactNode } from "react";

import { Nav } from "@/components/nav";
import { SignOut } from "@/components/sign-out";
import { currentSession } from "@/server/auth";

import "./globals.css";

// Every page is rendered per request: the CSP nonce (src/proxy.ts) and the session differ each time,
// and status pages must never be served from a cache.
export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: { default: "YouTube Automation", template: "%s · YouTube Automation" },
  robots: { index: false, follow: false },
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const signedIn = (await currentSession()) !== null;
  return (
    <html lang="en">
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <header className="site-header">
          <span className="brand">YouTube Automation</span>
          {signedIn ? (
            <>
              <Nav />
              <div className="header-end">
                <SignOut />
              </div>
            </>
          ) : null}
        </header>
        <main id="main" tabIndex={-1}>
          {children}
        </main>
      </body>
    </html>
  );
}
