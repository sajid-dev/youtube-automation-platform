"use client";

import { AnimatePresence, LazyMotion, MotionConfig, domAnimation, m } from "motion/react";
import type { ReactNode } from "react";

// Motion is used only for changes the Operator causes (a result appearing, a selection bar, hover and
// press feedback, the active navigation marker). Nothing is hidden by an initial animation in the
// server HTML: the CSP (style-src 'self') would drop such inline styles, and content must be readable
// at once. reducedMotion="user" turns animation off when the system asks for reduced motion.
export const SPRING = { type: "spring", stiffness: 520, damping: 38, mass: 0.7 } as const;
export const FADE = { duration: 0.18, ease: [0.2, 0, 0, 1] } as const;

export function MotionProvider({ children }: { children: ReactNode }) {
  return (
    <LazyMotion features={domAnimation} strict>
      <MotionConfig reducedMotion="user">{children}</MotionConfig>
    </LazyMotion>
  );
}

/** A status line that fades and slides in when it appears or changes. */
export function StatusMessage({ message }: { message: { ok: boolean; text: string } | null }) {
  return (
    <AnimatePresence mode="wait" initial={false}>
      {message ? (
        <m.span key={message.text} role="status" className={message.ok ? "text-sm text-success" : "text-sm text-destructive"}
          initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4, transition: { duration: 0.12 } }}
          transition={FADE}>
          {message.text}
        </m.span>
      ) : null}
    </AnimatePresence>
  );
}

export { AnimatePresence, m };
