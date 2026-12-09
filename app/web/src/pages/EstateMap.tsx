import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Camera, ClipboardList, Images, Info, MapPinned, MousePointerClick, X } from "lucide-react";
import { api } from "../api";
import { useAuth, useEstate, useLoad } from "../state";
import { AuthImg, Card, DataBadge, Empty, ErrorBox, Spinner, fmt, fmtDate } from "../ui";
import { WeatherCard } from "../Weather";

type Row = {
  block_id: number; code: string; planting_year: number | null; area_ha: number | null; observations: number; inflorescences: number | null;
  per_observation: number | null; palms_observed: number; pending_reviews: number | null; in_progress: number; last_observed: string | null;
  latest_observation_ids: number[]; male_tags: number; female_tags: number; sex_ratio_female_pct: number | null; weevils_per_spikelet: number | null; weevil_counts: number;
  fruit_set_pct: number | null; bunch_analyses: number;
};
type Summary = { estate: { id: number; name: string; data_class: string; has_location: boolean }; layout: string; blocks: Row[] };

const LAYERS = [
  { key: "per_observation", label: "Inflorescences / capture", unit: "", d: 1, sub: (r: Row) => `${r.observations} capture${r.observations === 1 ? "" : "s"}` },
  { key: "inflorescences", label: "Inflorescences", unit: "", d: 0, sub: (r: Row) => `${r.observations} capture${r.observations === 1 ? "" : "s"}` },
  { key: "observations", label: "Captures", unit: "", d: 0, sub: (r: Row) => (r.last_observed ? `last ${fmtDate(r.last_observed)}` : "none yet") },
  { key: "pending_reviews", label: "Awaiting review", unit: "", d: 0, sub: () => "detections" },
  { key: "sex_ratio_female_pct", label: "Female sex ratio", unit: "%", d: 1, sub: (r: Row) => `${r.male_tags}M / ${r.female_tags}F` },
  { key: "fruit_set_pct", label: "Fruit set", unit: "%", d: 1, sub: (r: Row) => `${r.bunch_analyses} bunch${r.bunch_analyses === 1 ? "" : "es"}` },
] as const;
type LayerKey = (typeof LAYERS)[number]["key"];
const PERIODS: [number | null, string][] = [[30, "30 days"], [90, "90 days"], [null, "All time"]];
const RAMP = ["var(--m0)", "var(--m1)", "var(--m2)", "var(--m3)", "var(--m4)"];

export default function EstateMap() {
  const { estate, estateId } = useEstate(); const { can } = useAuth();
  const [layer, setLayer] = useState<LayerKey>("per_observation");
  const [days, setDays] = useState<number | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const { data, loading, error } = useLoad(
    () => (estateId ? api<Summary>(`/api/feature1/block-summary?estate_id=${estateId}${days ? `&days=${days}` : ""}`) : Promise.resolve(null)), [estateId, days]);
  const L = LAYERS.find((l) => l.key === layer)!;
  const val = (r: Row) => r[layer] as number | null;
  const max = useMemo(() => Math.max(0, ...(data?.blocks ?? []).map((r) => val(r) ?? 0)), [data, layer]); // eslint-disable-line
  const step = (v: number) => (max <= 0 ? 0 : Math.min(4, Math.floor((v / max) * 4.999)));
  const blocks = data?.blocks ?? [];
  const cols = blocks.length <= 4 ? Math.max(1, blocks.length) : Math.min(8, Math.ceil(Math.sqrt(blocks.length * 1.6)));
  const cur = blocks.find((b) => b.block_id === sel) ?? null;
  const today = new Date().toISOString().slice(0, 10);
  const totals = blocks.reduce((a, r) => ({ c: a.c + r.observations, i: a.i + (r.inflorescences ?? 0), p: a.p + (r.pending_reviews ?? 0),
    t: a.t + r.male_tags + r.female_tags, active: a.active + (r.observations ? 1 : 0) }), { c: 0, i: 0, p: 0, t: 0, active: 0 });

  if (error) return <ErrorBox msg={error} />;
  if (!estateId) return <Card><Empty title="No estate yet">Add an estate and its blocks under Estates & blocks.</Empty></Card>;
  return (
    <div className="grid" style={{ gap: 22 }}>
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <div className="eyebrow"><MapPinned size={14} />Estate map</div>
          <h1>{estate?.name ?? "Estate"} <DataBadge c={estate?.data_class ?? "real"} /></h1>
        </div>
        <div className="seg" role="group" aria-label="Period">
          {PERIODS.map(([d, l]) => <button key={l} className={days === d ? "on" : ""} onClick={() => setDays(d)}>{l}</button>)}
        </div>
      </div>

      <div className="map-layout">
        <div className="grid" style={{ gap: 18 }}>
          <section className="card map-stage">
            <div className="map-toolbar">
              <div className="seg" role="group" aria-label="Map layer">
                {LAYERS.map((l) => <button key={l.key} className={layer === l.key ? "on" : ""} onClick={() => setLayer(l.key)}>{l.label}</button>)}
              </div>
            </div>
            {loading && !data ? <Spinner label="Loading blocks" /> : !blocks.length ? <Empty title="No blocks in this estate">Add blocks under Estates & blocks.</Empty> : (
              <div className="map-grid" style={{ ["--cols" as string]: cols, ["--cols-sm" as string]: Math.min(cols, 3) }}>
                {blocks.map((r) => {
                  const v = val(r); const has = v != null; const s = has ? step(v!) : -1;
                  return (
                    <button key={r.block_id} className={`tile${!has ? " nodata" : s >= 3 ? " dark" : ""}${sel === r.block_id ? " sel" : ""}`}
                      style={has ? { background: RAMP[s] } : undefined} onClick={() => setSel(sel === r.block_id ? null : r.block_id)}
                      aria-pressed={sel === r.block_id} aria-label={`Block ${r.code}: ${has ? `${fmt(v, L.d)}${L.unit} ${L.label}` : "no data"}`}>
                      {r.in_progress > 0 && <span className="live-dot" title="Analysis in progress" />}
                      <span className="code">{r.code}</span>
                      <span><span className="val num">{has ? `${fmt(v, v! % 1 ? L.d : 0)}${L.unit}` : "No data"}</span>
                        <span className="sub" style={{ display: "block" }}>{has ? L.sub(r) : "nothing recorded"}</span></span>
                    </button>);
                })}
              </div>
            )}
            <div className="map-legend">
              <span className="strong" style={{ color: "var(--ink-2)" }}>{L.label}</span>
              <span className="ramp">{fmt(0)}{RAMP.map((c) => <i key={c} style={{ background: c }} />)}{fmt(max, max % 1 ? 1 : 0)}{L.unit}</span>
              <span className="ramp"><span className="swatch-nodata" />no data</span>
              <span style={{ marginLeft: "auto", display: "inline-flex", gap: 6, alignItems: "center" }}><Info size={13} />Schematic grid</span>
            </div>
          </section>

          {blocks.length > 0 && (
            <Card title="All blocks" sub={`${blocks.length} total`} pad={false}>
              <div className="table-wrap"><table className="t">
                <thead><tr><th>Block</th><th>Captures</th><th>Inflorescences</th><th>Sex ratio (% F)</th><th>Fruit set</th><th>Last capture</th></tr></thead>
                <tbody>{blocks.map((r) => (
                  <tr key={r.block_id} className="click" onClick={() => setSel(r.block_id)}
                    style={sel === r.block_id ? { background: "var(--brand-soft)" } : undefined}>
                    <td className="strong">{r.code}</td>
                    <td className="num">{r.observations}</td>
                    <td className="num">{r.inflorescences ?? "–"}</td>
                    <td className="num">{r.sex_ratio_female_pct == null ? "–" : `${fmt(r.sex_ratio_female_pct, 1)}%`}</td>
                    <td className="num">{r.fruit_set_pct == null ? "–" : `${fmt(r.fruit_set_pct, 1)}%`}</td>
                    <td>{r.last_observed ? fmtDate(r.last_observed) : <span className="muted">–</span>}</td>
                  </tr>
                ))}</tbody>
              </table></div>
            </Card>
          )}
        </div>

        <aside className="panel">
          {cur ? (
            <section className="card">
              <div className="panel-head" style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
                <div><div className="eyebrow" style={{ marginBottom: 4 }}>Block</div><h2>{cur.code}</h2>
                  <div className="muted small">{[cur.planting_year && `Planted ${cur.planting_year}`, cur.area_ha && `${cur.area_ha} ha`].filter(Boolean).join(" · ") || "No block details recorded"}</div></div>
                <button className="btn ghost sm" onClick={() => setSel(null)} aria-label="Close block"><X size={16} /></button>
              </div>
              <div className="stat-list" style={{ marginTop: 14 }}>
                <div><b className="num">{cur.observations}</b><span>captures</span></div>
                <div><b className="num">{cur.inflorescences ?? "–"}</b><span>inflorescences</span></div>
                <div><b className="num">{fmt(cur.per_observation, 1)}</b><span>per capture</span></div>
                <div><b className="num">{cur.palms_observed}</b><span>palms observed</span></div>
                <div><b className="num">{cur.male_tags} / {cur.female_tags}</b><span>male / female tags</span></div>
                <div><b className="num">{cur.fruit_set_pct == null ? "–" : `${fmt(cur.fruit_set_pct, 1)}%`}</b><span>fruit set (measured)</span></div>
              </div>
              <div className="card-body grid" style={{ gap: 14 }}>
                {cur.latest_observation_ids.length > 0 && <div>
                  <div className="muted small" style={{ marginBottom: 8 }}>Latest captures{cur.last_observed ? ` · ${fmtDate(cur.last_observed)}` : ""}</div>
                  <div className="strip">{cur.latest_observation_ids.map((id) => <Link key={id} to={`/pollination/observations/${id}`} title={`Capture #${id}`}>
                    <AuthImg src={`/api/feature1/observations/${id}/thumb`} alt={`Capture ${id}`} /></Link>)}</div></div>}
                {(cur.pending_reviews ?? 0) > 0 && can("agronomist", "admin") && <Link to="/pollination/review" className="notice amber" style={{ textDecoration: "none" }}>
                  <Info size={16} /><span><b>{cur.pending_reviews}</b> detection{cur.pending_reviews === 1 ? "" : "s"} in this block await expert review</span></Link>}
                <div className="actions">
                  {can("worker", "admin") && <Link to={`/pollination/capture?block=${cur.block_id}`} className="btn primary"><Camera size={15} />Capture here</Link>}
                  <Link to={`/pollination/observations?block=${cur.block_id}`} className="btn"><Images size={15} />Captures</Link>
                  <Link to={`/pollination/census?block=${cur.block_id}`} className="btn"><ClipboardList size={15} />Census</Link>
                </div>
              </div>
            </section>
          ) : (
            <section className="card">
              <div className="panel-head"><div className="eyebrow" style={{ marginBottom: 4 }}>Estate summary</div><h2>{data ? `${blocks.length} blocks` : "…"}</h2>
                <div className="muted small">{data ? `${totals.active} with captures ${days ? `in the last ${days} days` : "so far"}` : ""}</div></div>
              <div className="stat-list" style={{ marginTop: 14 }}>
                <div><b className="num">{totals.c}</b><span>captures</span></div>
                <div><b className="num">{totals.i}</b><span>inflorescences</span></div>
                <div><b className="num">{totals.t}</b><span>tagged inflorescences</span></div>
                <div><b className="num">{totals.p}</b><span>awaiting review</span></div>
              </div>
              <div className="card-body" style={{ display: "flex", gap: 10, alignItems: "center", color: "var(--ink-3)" }}>
                <MousePointerClick size={18} /><span className="small">Select a block to view details.</span>
              </div>
              <div className="card-body" style={{ paddingTop: 0 }}><Link to="/pollination" className="btn" style={{ width: "100%" }}>Open insights <ArrowRight size={15} /></Link></div>
            </section>
          )}
          <WeatherCard estateId={estateId} end={today} title="Estate weather" />
        </aside>
      </div>
    </div>
  );
}
