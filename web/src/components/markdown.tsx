import Link from "next/link";
import { Children, isValidElement, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { CodeBlock } from "@/components/code-block";
import { Table } from "@/components/ui/table";
import { docLink, headingId } from "@/lib/setup-docs";

// A runbook rendered on the server (FR-1717). HTML in the Markdown is shown as text, never run
// (react-markdown without rehype-raw), and links are mapped by docLink: runbooks become their tab,
// outside addresses open in a new tab, repository paths stay text.

/** The plain text of rendered children, for heading anchors and the copy button. */
export function textOf(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return textOf(node.props.children);
  return Children.toArray(node).map(textOf).join("");
}

const components: Components = {
  h1: ({ children }) => <h2 className="text-xl font-semibold tracking-tight">{children}</h2>,
  h2: ({ children }) => {
    const id = headingId(textOf(children));
    return <h3 id={id} className="mt-6 scroll-mt-20 border-b pb-2 text-lg font-semibold tracking-tight">{children}</h3>;
  },
  h3: ({ children }) => <h4 id={headingId(textOf(children))} className="mt-4 scroll-mt-20 text-base font-semibold">{children}</h4>,
  h4: ({ children }) => <h5 id={headingId(textOf(children))} className="mt-3 scroll-mt-20 font-semibold">{children}</h5>,
  p: ({ children }) => <p className="leading-relaxed">{children}</p>,
  ul: ({ children }) => <ul className="ml-5 flex list-disc flex-col gap-1.5">{children}</ul>,
  ol: ({ children, start }) => <ol start={start} className="ml-5 flex list-decimal flex-col gap-1.5">{children}</ol>,
  li: ({ children }) => <li className="pl-1 leading-relaxed [&>ol]:mt-1.5 [&>ul]:mt-1.5">{children}</li>,
  blockquote: ({ children }) => <blockquote className="border-l-2 pl-4 text-muted-foreground">{children}</blockquote>,
  hr: () => <hr className="border-border" />,
  code: ({ children, className }) => (
    <code className={className ?? "rounded bg-muted px-1 py-0.5 font-mono text-[0.85em] break-words"}>{children}</code>
  ),
  pre: ({ children }) => <CodeBlock text={textOf(children).replace(/\n$/, "")}>{children}</CodeBlock>,
  table: ({ children }) => <Table>{children}</Table>,
  a: ({ href, children }) => {
    const to = docLink(href);
    if (to.kind === "internal") return to.href.startsWith("#") ? <a href={to.href}>{children}</a> : <Link href={to.href}>{children}</Link>;
    if (to.kind === "external") return <a href={to.href} target="_blank" rel="noreferrer noopener">{children}</a>;
    return <span title={href}>{children}</span>;
  },
  img: ({ alt }) => <span>{alt}</span>,
};

export function Markdown({ source }: { source: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-3 text-sm" data-testid="runbook">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>{source}</ReactMarkdown>
    </div>
  );
}
