"use client";

import { useEffect, useRef, useState, type RefObject } from "react";

import { Table } from "@/components/ui/table";
import { aGrain, bucketName, bucketTick, formatTick, niceScale, stackTotals, type Grain, type Matrix } from "@/lib/charts";

// SVG charts drawn from server data. Colours are CSS classes (.sN fills, .lN strokes) so the light and
// dark themes swap them; no inline style is used (CSP style-src 'self'). The readout above each plot is
// the hover layer: it lists every series for the day under the pointer or keyboard focus. Every chart
// also has a table view, so nothing depends on hover or colour alone.

// The drawing is as wide as the chart's box (measured after the first paint), so one SVG unit is one
// CSS pixel and the 11px labels stay 11px in a full-width chart and in a half-width one.
const DEFAULT_W = 720;
const H = 240;
const PAD = { top: 12, right: 12, bottom: 28, left: 52 };
const PLOT_H = H - PAD.top - PAD.bottom;
const plotW = (w: number) => w - PAD.left - PAD.right;

function useWidth(): [RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(DEFAULT_W);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.max(280, Math.round(entry.contentRect.width)));
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

type Props = { title: string; matrix: Matrix; money?: boolean; testId: string };

function Legend({ matrix, kind }: { matrix: Matrix; kind: "rect" | "line" }) {
  if (matrix.series.length < 2) return null;
  return (
    <ul className="legend flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {matrix.series.map((s) => (
        <li key={s.key} className="inline-flex items-center gap-1.5"><svg width="14" height="10" aria-hidden="true">
          {kind === "rect" ? <rect className={`s${s.slot}`} x="0" y="0" width="14" height="10" rx="2" />
            : <line className={`l${s.slot}`} x1="0" y1="5" x2="14" y2="5" />}
        </svg>{s.key}</li>
      ))}
    </ul>
  );
}

function Readout({ matrix, index, money }: { matrix: Matrix; index: number | null; money: boolean }) {
  const fmt = (v: number) => (money ? `$${v.toFixed(2)}` : String(v));
  if (index === null) return <p className="readout flex min-h-6 items-center text-xs text-muted-foreground">Point at or focus {aGrain(matrix.grain)} to read its values.</p>;
  return (
    <p className="readout flex min-h-6 flex-wrap items-center gap-x-4 gap-y-1 text-xs tabular-nums" aria-live="polite">
      <strong>{bucketName(matrix.days[index] ?? "", matrix.grain)}</strong>
      {matrix.series.map((s) => (
        <span key={s.key} className="inline-flex items-center gap-1.5 text-muted-foreground">
          <svg width="12" height="4" aria-hidden="true"><line className={`l${s.slot}`} x1="0" y1="2" x2="12" y2="2" /></svg>
          <b className="text-foreground">{fmt((s.values[index] ?? 0))}</b> {s.key}
        </span>
      ))}
    </p>
  );
}

function TableView({ matrix, money }: { matrix: Matrix; money: boolean }) {
  return (
    <details className="group">
      <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Table view</summary>
      <Table className="mt-2">
          <thead><tr><th>{matrix.grain === "month" ? "Month" : matrix.grain === "week" ? "Week of" : matrix.grain === "hour" ? "Hour" : "Day"}</th>{matrix.series.map((s) => <th key={s.key}>{s.key}</th>)}</tr></thead>
          <tbody>
            {matrix.days.map((d, i) => (
              <tr key={d}><td className="whitespace-nowrap">{matrix.grain === "month" || matrix.grain === "hour" ? bucketName(d, matrix.grain) : d}</td>
                {matrix.series.map((s) => <td key={s.key} className="num">{money ? (s.values[i] ?? 0).toFixed(2) : (s.values[i] ?? 0)}</td>)}</tr>
            ))}
          </tbody>
      </Table>
    </details>
  );
}

function Axes({ ticks, max, days, grain, money, w }: { ticks: number[]; max: number; days: string[]; grain?: Grain; money: boolean; w: number }) {
  const every = Math.max(1, Math.ceil(days.length / Math.max(4, Math.floor(plotW(w) / 70))));
  const step = plotW(w) / Math.max(days.length, 1);
  return (
    <g className="axes">
      {ticks.map((t) => {
        const y = PAD.top + PLOT_H - (t / max) * PLOT_H;
        return (
          <g key={t}>
            <line className={t === 0 ? "baseline" : "gridline"} x1={PAD.left} x2={w - PAD.right} y1={y} y2={y} />
            <text className="tick" x={PAD.left - 6} y={y + 4} textAnchor="end">{formatTick(t, money)}</text>
          </g>
        );
      })}
      {days.map((d, i) => (i % every === 0 ? (
        <text key={d} className="tick" x={PAD.left + step * (i + 0.5)} y={H - 8} textAnchor="middle">{bucketTick(d, grain)}</text>
      ) : null))}
    </g>
  );
}

/** Hit columns: one transparent, focusable band per day (larger than any mark). */
function HitBands({ days, onPick, w }: { days: string[]; onPick: (i: number | null) => void; w: number }) {
  const step = plotW(w) / Math.max(days.length, 1);
  return (
    <g>
      {days.map((d, i) => (
        <rect key={d} className="hit" x={PAD.left + step * i} y={PAD.top} width={step} height={PLOT_H} tabIndex={0}
          aria-label={d} onPointerEnter={() => onPick(i)} onFocus={() => onPick(i)} />
      ))}
    </g>
  );
}

export function StackedColumns({ title, matrix, money = false, testId }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const [box, W] = useWidth();
  const totals = stackTotals(matrix);
  const { max, ticks } = niceScale(Math.max(0, ...totals), 4, money ? 0.01 : 1);
  const step = plotW(W) / Math.max(matrix.days.length, 1);
  const bar = Math.min(24, Math.max(2, step - 2));
  const y = (v: number) => (v / max) * PLOT_H;
  return (
    <figure className="chart m-0 flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-5 shadow-xs" data-testid={testId}>
      <figcaption className="text-sm font-semibold">{title}</figcaption>
      <Legend matrix={matrix} kind="rect" />
      <Readout matrix={matrix} index={hover} money={money} />
      <div ref={box} className="w-full">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title} onPointerLeave={() => setHover(null)}>
        <Axes ticks={ticks} max={max} days={matrix.days} grain={matrix.grain} money={money} w={W} />
        {matrix.days.map((d, i) => {
          let base = PAD.top + PLOT_H;
          const x = PAD.left + step * i + (step - bar) / 2;
          const parts = matrix.series.filter((s) => (s.values[i] ?? 0) > 0);
          return (
            <g key={d} className={hover === i ? "hovered" : undefined}>
              {parts.map((s, k) => {
                const h = Math.max(y((s.values[i] ?? 0)) - (k < parts.length - 1 ? 2 : 0), 1); // 2px surface gap
                base -= y((s.values[i] ?? 0));
                const top = k === parts.length - 1;
                return top
                  ? <path key={s.key} className={`s${s.slot}`} d={roundedTop(x, base, bar, h)} />
                  : <rect key={s.key} className={`s${s.slot}`} x={x} y={base + 2} width={bar} height={h} />;
              })}
            </g>
          );
        })}
        <HitBands days={matrix.days} onPick={setHover} w={W} />
      </svg>
      </div>
      <TableView matrix={matrix} money={money} />
    </figure>
  );
}

/** A column with a 4px rounded data end and a square base. */
function roundedTop(x: number, y: number, w: number, h: number): string {
  const r = Math.min(4, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

export function LineChart({ title, matrix, money = false, testId }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const [box, W] = useWidth();
  const { max, ticks } = niceScale(Math.max(0, ...matrix.series.flatMap((s) => s.values)), 4, 1);
  const step = plotW(W) / Math.max(matrix.days.length, 1);
  const px = (i: number) => PAD.left + step * (i + 0.5);
  const py = (v: number) => PAD.top + PLOT_H - (v / max) * PLOT_H;
  const last = matrix.days.length - 1;
  return (
    <figure className="chart m-0 flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-5 shadow-xs" data-testid={testId}>
      <figcaption className="text-sm font-semibold">{title}</figcaption>
      <Legend matrix={matrix} kind="line" />
      <Readout matrix={matrix} index={hover} money={money} />
      <div ref={box} className="w-full">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title} onPointerLeave={() => setHover(null)}>
        <Axes ticks={ticks} max={max} days={matrix.days} grain={matrix.grain} money={money} w={W} />
        {hover !== null ? <line className="crosshair" x1={px(hover)} x2={px(hover)} y1={PAD.top} y2={PAD.top + PLOT_H} /> : null}
        {matrix.series.map((s) => (
          <g key={s.key}>
            <polyline className={`line l${s.slot}`} points={s.values.map((v, i) => `${px(i)},${py(v)}`).join(" ")} />
            {last >= 0 ? <circle className={`dot s${s.slot}`} cx={px(last)} cy={py((s.values[last] ?? 0))} r="4" /> : null}
            {hover !== null ? <circle className={`dot s${s.slot}`} cx={px(hover)} cy={py((s.values[hover] ?? 0))} r="4" /> : null}
          </g>
        ))}
        <HitBands days={matrix.days} onPick={setHover} w={W} />
      </svg>
      </div>
      <TableView matrix={matrix} money={money} />
    </figure>
  );
}

/** One series as horizontal bars (no legend: the title names it), value at the bar end. */
export function HBars({ title, rows, money = false, testId }: { title: string; rows: { label: string; value: number }[]; money?: boolean; testId: string }) {
  const [box, width] = useWidth();
  const { max } = niceScale(Math.max(0, ...rows.map((r) => r.value)), 4, money ? 0.01 : 1);
  const rowH = 30, labelW = 160, valueW = 80;
  const barMax = width - labelW - valueW;
  const fmt = (v: number) => (money ? `$${v.toFixed(2)}` : String(v));
  return (
    <figure className="chart m-0 flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-5 shadow-xs" data-testid={testId}>
      <figcaption className="text-sm font-semibold">{title}</figcaption>
      <div ref={box} className="w-full">
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">No data in this range.</p> : (
        <svg viewBox={`0 0 ${width} ${rows.length * rowH + 4}`} role="img" aria-label={title}>
          {rows.map((r, i) => {
            const w = Math.max((r.value / max) * barMax, r.value > 0 ? 2 : 0);
            const yy = i * rowH + 4;
            return (
              <g key={r.label} tabIndex={0} aria-label={`${r.label}: ${fmt(r.value)}`}>
                <text className="tick" x={labelW - 8} y={yy + 16} textAnchor="end">{r.label.length > 22 ? `${r.label.slice(0, 21)}…` : r.label}</text>
                {w > 0 ? <path className="s1" d={roundedRight(labelW, yy + 4, w, 18)} /> : null}
                <text className="bar-value" x={labelW + w + 6} y={yy + 17}>{fmt(r.value)}</text>
              </g>
            );
          })}
        </svg>
      )}
      </div>
    </figure>
  );
}

function roundedRight(x: number, y: number, w: number, h: number): string {
  const r = Math.min(4, w, h / 2);
  return `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h - r}Q${x + w},${y + h} ${x + w - r},${y + h}H${x}Z`;
}
