"use client";

import { motion } from "motion/react";
import { useId, useMemo, useRef, useState } from "react";
import { Table2, LineChart as LineIcon } from "lucide-react";
import { cx } from "@/lib/format";

/* Validated categorical slots for the dark surface (dataviz reference palette, dark column).
   Series colour marks identity only; all text stays in the text inks. */
export const SERIES = ["#338ced", "#e76624", "#00a888"] as const;

function niceMax(v: number) {
  if (v <= 4) return 4;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5 text-xs text-ink-2">
          <span className="h-[3px] w-3.5 rounded-full" style={{ background: i.color }} />
          {i.label}
        </li>
      ))}
    </ul>
  );
}

function TableToggle({ table, setTable }: { table: boolean; setTable: (v: boolean) => void }) {
  return (
    <button
      onClick={() => setTable(!table)}
      className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-muted hover:bg-raised hover:text-ink"
      aria-pressed={table}
    >
      {table ? <LineIcon size={13} /> : <Table2 size={13} />}
      {table ? "Show chart" : "Show table"}
    </button>
  );
}

/* ---------------------------------------------------------------- Line chart with crosshair tooltip */
export function LineChart<T extends Record<string, string | number>>({ data, x, series, xLabel, height = 220 }: {
  data: T[];
  x: keyof T & string;
  series: { key: keyof T & string; label: string }[];
  xLabel: (v: string) => string;
  height?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const W = 640;
  const H = height;
  const pad = { l: 34, r: 16, t: 12, b: 26 };
  const max = niceMax(Math.max(1, ...data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0))));
  const xs = (i: number) => pad.l + (i * (W - pad.l - pad.r)) / Math.max(1, data.length - 1);
  const ys = (v: number) => pad.t + (1 - v / max) * (H - pad.t - pad.b);
  const ticks = [0, max / 2, max];
  const empty = data.every((d) => series.every((s) => !Number(d[s.key])));

  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-3">
        <Legend items={series.map((s, i) => ({ label: s.label, color: SERIES[i] }))} />
        <TableToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-muted">
              <tr>
                <th className="py-1.5 font-medium">Week of</th>
                {series.map((s) => <th key={s.key} className="py-1.5 text-right font-medium">{s.label}</th>)}
              </tr>
            </thead>
            <tbody className="tnum">
              {data.map((d) => (
                <tr key={String(d[x])} className="border-t border-line-soft">
                  <td className="py-1.5 text-ink-2">{xLabel(String(d[x]))}</td>
                  {series.map((s) => <td key={s.key} className="py-1.5 text-right text-ink">{d[s.key]}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div ref={box} className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img"
            aria-label={`${series.map((s) => s.label).join(", ")} per week`}
            onPointerMove={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              const px = ((e.clientX - r.left) / r.width) * W;
              const i = Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (data.length - 1));
              setHover(Math.max(0, Math.min(data.length - 1, i)));
            }}
            onPointerLeave={() => setHover(null)}
          >
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.l} x2={W - pad.r} y1={ys(t)} y2={ys(t)} stroke="#1a2440" strokeWidth="1" />
                <text x={pad.l - 8} y={ys(t) + 4} textAnchor="end" fontSize="11" fill="#5d6886" className="tnum">{t}</text>
              </g>
            ))}
            {data.map((d, i) => (i % 2 === (data.length - 1) % 2 || data.length < 6) && (
              <text key={i} x={xs(i)} y={H - 6} textAnchor="middle" fontSize="11" fill="#5d6886">{xLabel(String(d[x]))}</text>
            ))}
            {hover !== null && <line x1={xs(hover)} x2={xs(hover)} y1={pad.t} y2={H - pad.b} stroke="#8591ad" strokeOpacity="0.5" strokeDasharray="3 3" />}
            {series.map((s, si) => {
              const pts = data.map((d, i) => `${xs(i)},${ys(Number(d[s.key]) || 0)}`).join(" ");
              return (
                <g key={s.key}>
                  <motion.polyline points={pts} fill="none" stroke={SERIES[si]} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"
                    initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1, delay: si * 0.15, ease: [0.22, 1, 0.36, 1] }} />
                  {hover !== null && (
                    <circle cx={xs(hover)} cy={ys(Number(data[hover][s.key]) || 0)} r="4.5" fill={SERIES[si]} stroke="#10172a" strokeWidth="2" />
                  )}
                </g>
              );
            })}
          </svg>
          {empty && (
            <p className="pointer-events-none absolute inset-0 grid place-items-center text-sm text-muted">
              Nothing yet. This fills in as you add leads and send emails.
            </p>
          )}
          {hover !== null && !empty && (
            <div
              className="pointer-events-none absolute top-2 z-10 min-w-40 rounded-lg border border-line bg-raised px-3 py-2 text-xs shadow-xl"
              style={{ left: `${(xs(hover) / W) * 100}%`, transform: `translateX(${hover > data.length / 2 ? "calc(-100% - 12px)" : "12px"})` }}
            >
              <p className="mb-1 font-medium text-ink">Week of {xLabel(String(data[hover][x]))}</p>
              {series.map((s, si) => (
                <p key={s.key} className="flex items-center justify-between gap-4 text-ink-2">
                  <span className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: SERIES[si] }} />{s.label}</span>
                  <span className="tnum text-ink">{data[hover][s.key]}</span>
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- Bar list (one hue, magnitude) */
export function BarList({ rows, format = (n) => String(n), color = SERIES[0] }: {
  rows: { label: string; value: number; hint?: string }[];
  format?: (n: number) => string;
  color?: string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="space-y-2.5">
      {rows.map((r, i) => (
        <li key={r.label} className="group" title={r.hint}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-[13px]">
            <span className="text-ink-2">{r.label}</span>
            <span className="tnum text-ink">{format(r.value)}</span>
          </div>
          <div className="h-2 rounded-full bg-line-soft">
            <motion.div className="h-full rounded-full" style={{ background: color }}
              initial={{ width: 0 }} animate={{ width: `${(r.value / max) * 100}%` }}
              transition={{ type: "spring", stiffness: 110, damping: 20, delay: i * 0.04 }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/* ---------------------------------------------------------------- Grouped bars (≤ 2 series) with hover */
export function GroupedBars<T extends Record<string, string | number>>({ data, x, series, xLabel, format, height = 220 }: {
  data: T[];
  x: keyof T & string;
  series: { key: keyof T & string; label: string }[];
  xLabel: (v: string) => string;
  format: (n: number) => string;
  height?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const clip = useId();
  const W = 640;
  const H = height;
  const pad = { l: 52, r: 8, t: 12, b: 26 };
  const max = niceMax(Math.max(1, ...data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0))));
  const band = (W - pad.l - pad.r) / data.length;
  const barW = Math.min(22, (band - 16) / series.length - 2);
  const ys = (v: number) => pad.t + (1 - v / max) * (H - pad.t - pad.b);
  const base = H - pad.b;
  const ticks = useMemo(() => [0, max / 2, max], [max]);

  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-3">
        <Legend items={series.map((s, i) => ({ label: s.label, color: SERIES[i] }))} />
        <TableToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted">
            <tr><th className="py-1.5 font-medium">Month</th>{series.map((s) => <th key={s.key} className="py-1.5 text-right font-medium">{s.label}</th>)}</tr>
          </thead>
          <tbody className="tnum">
            {data.map((d) => (
              <tr key={String(d[x])} className="border-t border-line-soft">
                <td className="py-1.5 text-ink-2">{xLabel(String(d[x]))}</td>
                {series.map((s) => <td key={s.key} className="py-1.5 text-right">{format(Number(d[s.key]))}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label={series.map((s) => s.label).join(" and ") + " by month"}>
            <defs><clipPath id={clip}><rect x="0" y="0" width={W} height={base} /></clipPath></defs>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.l} x2={W - pad.r} y1={ys(t)} y2={ys(t)} stroke="#1a2440" />
                <text x={pad.l - 8} y={ys(t) + 4} textAnchor="end" fontSize="11" fill="#5d6886" className="tnum">{format(t)}</text>
              </g>
            ))}
            {data.map((d, i) => {
              const cx0 = pad.l + band * i + band / 2;
              const groupW = series.length * (barW + 2) - 2;
              return (
                <g key={i} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}>
                  <rect x={pad.l + band * i} y={pad.t} width={band} height={base - pad.t} fill={hover === i ? "#172038" : "transparent"} />
                  <g clipPath={`url(#${clip})`}>
                    {series.map((s, si) => {
                      const v = Number(d[s.key]) || 0;
                      const h = base - ys(v);
                      return (
                        <motion.rect key={s.key} x={cx0 - groupW / 2 + si * (barW + 2)} width={barW} rx="4"
                          fill={SERIES[si]} initial={{ y: base, height: 0 }} animate={{ y: base - h, height: h + 4 }}
                          transition={{ type: "spring", stiffness: 120, damping: 18, delay: i * 0.04 }} />
                      );
                    })}
                  </g>
                  <text x={cx0} y={H - 6} textAnchor="middle" fontSize="11" fill="#5d6886">{xLabel(String(d[x]))}</text>
                </g>
              );
            })}
          </svg>
          {hover !== null && (
            <div className={cx("pointer-events-none absolute top-2 z-10 min-w-40 rounded-lg border border-line bg-raised px-3 py-2 text-xs shadow-xl")}
              style={{ left: `${((pad.l + band * hover + band / 2) / W) * 100}%`, transform: `translateX(${hover > data.length / 2 ? "calc(-100% - 12px)" : "12px"})` }}>
              <p className="mb-1 font-medium text-ink">{xLabel(String(data[hover][x]))}</p>
              {series.map((s, si) => (
                <p key={s.key} className="flex items-center justify-between gap-4 text-ink-2">
                  <span className="flex items-center gap-1.5"><span className="size-2 rounded-sm" style={{ background: SERIES[si] }} />{s.label}</span>
                  <span className="tnum text-ink">{format(Number(data[hover][s.key]))}</span>
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
