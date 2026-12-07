"use client";

import { createContext, useContext, type ReactNode } from "react";

import { can, type Permission, type Viewer } from "@/lib/permissions";

// The signed-in account for client components (FR-1719). Buttons that change data or start a run hide
// themselves when the account lacks the permission; the API routes refuse such requests anyway.
const ViewerContext = createContext<Viewer | null>(null);

export function ViewerProvider({ viewer, children }: { viewer: Viewer | null; children: ReactNode }) {
  return <ViewerContext.Provider value={viewer}>{children}</ViewerContext.Provider>;
}

export function useViewer(): Viewer | null {
  return useContext(ViewerContext);
}

export function useCan(permission: Permission | null): boolean {
  const viewer = useViewer();
  return permission !== null && can(viewer, permission);
}

/** Renders its children only for an account holding the permission. */
export function Can({ permission, children, otherwise = null }: { permission: Permission; children: ReactNode; otherwise?: ReactNode }) {
  return useCan(permission) ? children : otherwise;
}

/** Shown where a form would be, for an account without the permission. */
export function ViewOnlyNote({ what }: { what: string }) {
  return (
    <p className="text-sm text-muted-foreground" data-testid="view-only">
      View only: {what} needs a permission the Operator grants on the Users page.
    </p>
  );
}
