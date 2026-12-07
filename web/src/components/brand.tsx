import { Icon } from "@/components/icons";

/** The app mark and name, shaped like a workspace card at the top of the sidebar. */
export function Brand() {
  return (
    <div className="flex items-center gap-2.5 rounded-lg px-2 py-1.5">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-brand text-brand-foreground" aria-hidden="true">
        <Icon name="play" size={14} />
      </span>
      <span className="flex min-w-0 flex-col leading-tight">
        <span className="truncate text-sm font-semibold tracking-tight">YouTube Automation</span>
        <span className="truncate text-xs text-muted-foreground">Operator console</span>
      </span>
    </div>
  );
}
