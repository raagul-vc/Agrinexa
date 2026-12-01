// Small SVG charts following the dataviz method: single-series (no legend box - the card title names it),
// one validated hue, recessive grid, 4px rounded data-ends on bars, 2px lines, hover tooltip with hit targets
// larger than the marks, values readable as text in the tooltip.
import { useEffect, useRef, useState } from "react";
import { fmt } from "./ui";

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(200, e.contentRect.width)));
    ro.observe(ref.current); return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** Round axis: a "nice" step (1, 2, 5 × 10^k) and a max that is a whole number of steps. */
function niceScale(v: number, target = 4) {
  if (v <= 0) return { max: 1, ticks: [0, 1] };
  const raw = v / target; const p = Math.pow(10, Math.floor(Math.log10(raw))); const n = raw / p;
  const step = (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
  const max = Math.ceil(v / step) * step;
  const ticks: number[] = [];
  for (let t = 0; t <= max + step / 2; t += step) ticks.push(Math.round(t * 1e6) / 1e6);
  return { max, ticks };
}

const roundedTop = (x: number, y: number, w: number, h: number, r = 4) => {
  if (h <= 0) return "";
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
};

type Tip = { x: number; y: number; title: string; lines: string[] } | null;

export function BarChart({ data, color = "var(--series-1)", height = 240, unit = "", label }: {
  data: { label: string; value: number; sub?: string }[]; color?: string; height?: number; unit?: string; label: string;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>(null);
  const m = { t: 12, r: 8, b: 30, l: 40 };
  const iw = W - m.l - m.r, ih = height - m.t - m.b;
  const { max, ticks } = niceScale(Math.max(...data.map((d) => d.value), 0));
  const step = iw / Math.max(1, data.length); const bw = Math.max(6, Math.min(44, step * 0.62));
  const every = Math.ceil(data.length / Math.max(1, Math.floor(iw / 56)));
  return (
    <div className="chart" ref={ref} onMouseLeave={() => setTip(null)}>
      <svg height={height} role="img" aria-label={label}>
        <g transform={`translate(${m.l},${m.t})`}>
          {ticks.map((t) => (
            <g key={t} className="axis"><line className="gridline" x1={0} x2={iw} y1={ih - (t / max) * ih} y2={ih - (t / max) * ih} />
              <text x={-8} y={ih - (t / max) * ih + 4} textAnchor="end">{fmt(t, t % 1 ? 1 : 0)}</text></g>
          ))}
          {data.map((d, i) => {
            const h = (d.value / max) * ih; const x = i * step + (step - bw) / 2;
            return (
              <g key={d.label + i}>
                <path d={roundedTop(x, ih - h, bw, h)} fill={color} />
                {i % every === 0 && <text className="axis" x={x + bw / 2} y={ih + 18} textAnchor="middle" style={{ fill: "var(--ink-3)", fontSize: 11 }}>{d.label}</text>}
                <rect className="hit" x={i * step} y={0} width={step} height={ih}
                  onMouseEnter={() => setTip({ x: m.l + x + bw / 2, y: m.t + ih - h, title: d.label, lines: [`${fmt(d.value, d.value % 1 ? 1 : 0)}${unit}`, ...(d.sub ? [d.sub] : [])] })} />
              </g>
            );
          })}
          <line className="baseline" x1={0} x2={iw} y1={ih} y2={ih} />
        </g>
      </svg>
      {tip && <div className="tip" style={{ left: tip.x, top: tip.y }}><b>{tip.title}</b>{tip.lines.map((l) => <div key={l}>{l}</div>)}</div>}
    </div>
  );
}

export function AreaChart({ data, color = "var(--series-1)", height = 240, label, unit = "" }: {
  data: { label: string; value: number; sub?: string }[]; color?: string; height?: number; label: string; unit?: string;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const m = { t: 12, r: 12, b: 30, l: 40 };
  const iw = W - m.l - m.r, ih = height - m.t - m.b;
  const { max, ticks } = niceScale(Math.max(...data.map((d) => d.value), 0), 2);
  const x = (i: number) => (data.length <= 1 ? iw / 2 : (i / (data.length - 1)) * iw);
  const y = (v: number) => ih - (v / max) * ih;
  const line = data.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.value)}`).join("");
  const area = data.length ? `${line}L${x(data.length - 1)},${ih}L${x(0)},${ih}Z` : "";
  const every = Math.ceil(data.length / Math.max(1, Math.floor(iw / 64)));
  const gid = `g${label.replace(/\W/g, "")}`;
  return (
    <div className="chart" ref={ref}>
      <svg height={height} role="img" aria-label={label}
        onMouseMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); const px = e.clientX - r.left - m.l;
          setHover(Math.max(0, Math.min(data.length - 1, Math.round((px / iw) * (data.length - 1))))); }}
        onMouseLeave={() => setHover(null)}>
        <defs><linearGradient id={gid} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".22" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
        <g transform={`translate(${m.l},${m.t})`}>
          {ticks.map((t) => (
            <g key={t} className="axis"><line className="gridline" x1={0} x2={iw} y1={y(t)} y2={y(t)} /><text x={-8} y={y(t) + 4} textAnchor="end">{fmt(t, t % 1 ? 1 : 0)}</text></g>
          ))}
          <path d={area} fill={`url(#${gid})`} />
          <path d={line} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {data.map((d, i) => i % every === 0 && <text key={i} className="axis" x={x(i)} y={ih + 18} textAnchor="middle" style={{ fill: "var(--ink-3)", fontSize: 11 }}>{d.label}</text>)}
          <line className="baseline" x1={0} x2={iw} y1={ih} y2={ih} />
          {hover !== null && data[hover] && <>
            <line x1={x(hover)} x2={x(hover)} y1={0} y2={ih} stroke="var(--line-2)" strokeDasharray="3 3" />
            <circle cx={x(hover)} cy={y(data[hover].value)} r={5} fill={color} stroke="var(--surface)" strokeWidth={2} />
          </>}
        </g>
      </svg>
      {hover !== null && data[hover] && (
        <div className="tip" style={{ left: m.l + x(hover), top: m.t + y(data[hover].value) }}>
          <b>{data[hover].label}</b><div>{fmt(data[hover].value)}{unit}</div>{data[hover].sub && <div>{data[hover].sub}</div>}
        </div>
      )}
    </div>
  );
}
