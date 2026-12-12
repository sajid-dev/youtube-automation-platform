import Link from "next/link";

import { Icon } from "@/components/icons";
import { SignOut } from "@/components/sign-out";
import { roleLabel, type Viewer } from "@/lib/permissions";

/** The sidebar footer: who is signed in, with their role, and the sign-out button (FR-1719). */
export function UserMenu({ viewer }: { viewer: Viewer }) {
  return (
    <div className="flex items-center gap-2.5 rounded-lg px-2 py-1.5" data-testid="user-menu">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-secondary text-secondary-foreground" aria-hidden="true">
        <Icon name="user" size={16} />
      </span>
      <span className="flex min-w-0 flex-1 flex-col leading-tight">
        <Link href="/profile" className="truncate text-sm font-medium text-foreground no-underline hover:underline" title={`${viewer.username}: your profile`}>{viewer.displayName}</Link>
        <span className="truncate text-xs text-muted-foreground">{roleLabel(viewer)}</span>
      </span>
      <SignOut compact />
    </div>
  );
}
