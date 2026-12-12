/** The filled part of a progress bar. An SVG width attribute, because the CSP drops inline styles. */
export function ProgressFill({ done, total }: { done: number; total: number }) {
  return (
    <svg className="block size-full" aria-hidden="true">
      <rect className="fill-success transition-[width] duration-500" height="100%" rx="3" width={`${(done / total) * 100}%`} />
    </svg>
  );
}
