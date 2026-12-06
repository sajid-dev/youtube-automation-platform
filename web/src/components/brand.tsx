import { Icon } from "@/components/icons";

export function Brand() {
  return (
    <div className="flex h-9 items-center gap-3 px-3 text-sm font-semibold tracking-tight">
      <span className="flex size-[18px] items-center justify-center rounded-[5px] bg-brand text-brand-foreground" aria-hidden="true">
        <Icon name="play" size={10} />
      </span>
      YouTube Automation
    </div>
  );
}
