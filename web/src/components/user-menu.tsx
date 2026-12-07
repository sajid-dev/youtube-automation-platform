import { Icon } from "@/components/icons";
import { SignOut } from "@/components/sign-out";

/** The sidebar footer: who is signed in (the one Operator) and the sign-out button. */
export function UserMenu() {
  return (
    <div className="flex items-center gap-2.5 rounded-lg px-2 py-1.5">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-secondary text-secondary-foreground" aria-hidden="true">
        <Icon name="user" size={16} />
      </span>
      <span className="flex min-w-0 flex-1 flex-col leading-tight">
        <span className="truncate text-sm font-medium">Operator</span>
        <span className="truncate text-xs text-muted-foreground">Signed in</span>
      </span>
      <SignOut compact />
    </div>
  );
}
