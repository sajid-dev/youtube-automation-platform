import Link from "next/link";

// A row of links drawn like shadcn/ui tabs; the current one is marked with aria-current.
export function Segmented({ label, items }: { label: string; items: { href: string; label: string; current: boolean }[] }) {
  return (
    <nav aria-label={label} className="inline-flex h-9 items-center rounded-lg bg-muted p-1">
      {items.map((i) => (
        <Link key={i.href} href={i.href} aria-current={i.current ? "true" : undefined}
          className="inline-flex h-7 items-center rounded-md px-3 text-sm font-medium whitespace-nowrap text-muted-foreground no-underline transition-colors hover:text-foreground hover:no-underline aria-[current=true]:bg-card aria-[current=true]:text-foreground aria-[current=true]:shadow-xs">
          {i.label}
        </Link>
      ))}
    </nav>
  );
}
