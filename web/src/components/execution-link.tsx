export function ExecutionLink({ href, id }: { href: string | null; id: string | null }) {
  if (!id) return <span className="text-muted-foreground">—</span>;
  if (!href) return <code title="workflow not known for this stage">{id}</code>;
  return (
    <a href={href} target="_blank" rel="noreferrer noopener">
      {id}
    </a>
  );
}
