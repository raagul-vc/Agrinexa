import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, ClipboardPlus, Download, Flower2, Info, Leaf, Lightbulb, Search, Sprout, TrendingDown, TrendingUp } from "lucide-react";
import { api, download } from "../../api";
import { AreaChart } from "../../charts";
import { useEstate, useLoad } from "../../state";
import { Card, Empty, ErrorBox, Kpi, Modal, PageHead, Spinner, fmt } from "../../ui";

interface Driver { code: string; measured: string; about: string; loss_t_ha_mo: number | null; layer: "ridge" | "rule"; solution: string; recovery_frac: number }
interface BlockPred {
  block_id: number; code: string; area_ha: number | null; severity: string | null; primary_issue: string | null; female_pct: number | null;
  latest_actual_t_ha: number | null; latest_period: string | null; available: boolean; reason?: string;
  ridge_forecast_t_ha_mo?: number; baseline_t_ha_mo?: number; baseline_t_ha_yr?: number; predicted_t_ha_mo?: number; predicted_t_ha_yr?: number;
  potential_t_ha_mo?: number; potential_t_ha_yr?: number; low_t_ha?: number | null; high_t_ha?: number | null;
  m1_loss_t_ha?: number; m1_loss_pct?: number; m2_loss_t_ha?: number; m2_loss_pct?: number;
  recoverable_gain_t_ha_mo?: number; recoverable_gain_t_ha_yr?: number;
  m1_drivers?: Driver[]; m2_drivers?: Driver[]; info_drivers?: { code: string; label: string }[]; ridge_note?: string | null;
  solutions: { code: string; title: string; team: string }[];
}
interface Rules { m1: { code: string; about: string; recovery_pct: number; solution: string }[];
  m2: { code: string; about: string; penalty_pct: number; recovery_pct: number; solution: string }[]; ridge_recovery_pct: number; nbi_target: number }
interface Overview {
  estate: { id: number; name: string }; mode: string; horizon_months: number; model: { name: string; kind: string } | null; layers_note: string; rules: Rules;
  kpis: { predicted_t_ha_mo: number | null; predicted_t_ha_yr: number | null; baseline_t_ha_yr: number | null; potential_t_ha_mo: number | null;
    potential_t_ha_yr: number | null; recoverable_gain_t_ha_yr: number | null; recoverable_gain_t_yr: number; blocks_m1_loss: number; blocks_m2_loss: number;
    blocks_predicted: number; blocks_total: number; m1_loss_t_ha_mo: number | null; m2_loss_t_ha_mo: number | null };
  blocks: BlockPred[];
}
interface Detail { prediction: BlockPred; history: { period: string; t_ha: number }[]; model: { name: string } | null; layers_note: string; mode: string }
interface Sim { current_predicted_t_ha_mo: number; simulated_t_ha_mo: number; simulated_t_ha_yr: number; change_t_ha_mo: number; change_t_ha_yr: number;
  low_t_ha_mo: number | null; high_t_ha_mo: number | null; ridge_change_pct: number; horizon_months: number }

type Filter = "all" | "m1" | "m2" | "high";
type Sort = "gain" | "lowest" | "code";
const lossPct = (b: BlockPred) => (b.baseline_t_ha_mo ? ((b.baseline_t_ha_mo - (b.predicted_t_ha_mo ?? 0)) / b.baseline_t_ha_mo) * 100 : 0);
const f3 = (v: number | null | undefined) => (v == null ? "–" : fmt(v, 3));
const f2 = (v: number | null | undefined) => (v == null ? "–" : fmt(v, 2));
const natural = (a: BlockPred, b: BlockPred) => a.code.localeCompare(b.code, undefined, { numeric: true });

/** Yield Prediction: AI (Ridge) forecast adjusted for Module 1 + 2 issues, and the yield expected after Module 3 solutions. */
export default function YieldDashboard() {
  const { estate, estateId } = useEstate();
  const [horizon, setHorizon] = useState(1);
  const { data, error, loading } = useLoad(() => (estateId ? api<Overview>(`/api/yield/overview?estate_id=${estateId}&horizon=${horizon}`) : Promise.resolve(null)), [estateId, horizon]);
  const [q, setQ] = useState(""); const [filter, setFilter] = useState<Filter>("all"); const [sort, setSort] = useState<Sort>("gain");
  const [open, setOpen] = useState<number | null>(null);
  const list = useMemo(() => {
    const n = q.trim().toLowerCase();
    let rows = (data?.blocks ?? []).filter((b) => !n || b.code.toLowerCase().includes(n));
    if (filter === "m1") rows = rows.filter((b) => (b.m1_loss_t_ha ?? 0) > 0);
    if (filter === "m2") rows = rows.filter((b) => (b.m2_loss_t_ha ?? 0) > 0);
    if (filter === "high") rows = rows.filter((b) => b.available && lossPct(b) >= 20);
    const s = [...rows];
    if (sort === "gain") s.sort((a, b) => (b.recoverable_gain_t_ha_yr ?? -1) - (a.recoverable_gain_t_ha_yr ?? -1));
    else if (sort === "lowest") s.sort((a, b) => (a.predicted_t_ha_mo ?? 99) - (b.predicted_t_ha_mo ?? 99));
    else s.sort(natural);
    return s;
  }, [data, q, filter, sort]);

  if (error) return <ErrorBox msg={error} />;
  const k = data?.kpis;
  const counts: Record<Filter, number> = { all: data?.blocks.length ?? 0, m1: data?.blocks.filter((b) => (b.m1_loss_t_ha ?? 0) > 0).length ?? 0,
    m2: data?.blocks.filter((b) => (b.m2_loss_t_ha ?? 0) > 0).length ?? 0, high: data?.blocks.filter((b) => b.available && lossPct(b) >= 20).length ?? 0 };
  return (
    <div className="grid" style={{ gap: 18 }} data-testid="yield-dashboard">
      <PageHead eyebrow={<><TrendingUp size={14} />Yield Prediction</>} title="Yield Prediction"
        sub={<>{estate?.name} · AI forecast adjusted for pollination (M1) and nutrition / climate (M2) issues, and the yield expected after Block Solutions (M3)</>}
        actions={<div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {data?.mode === "monthly" && <label className="small muted" style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>Horizon
            <select className="select sm" value={horizon} onChange={(e) => setHorizon(Number(e.target.value))} data-testid="yield-horizon">
              {[1, 2, 3, 4, 5, 6].map((h) => <option key={h} value={h}>{h} month{h > 1 ? "s" : ""}</option>)}</select></label>}
          {estateId && <button className="btn sm" data-testid="yield-export" onClick={() => download(`/api/yield/export.csv?estate_id=${estateId}&horizon=${horizon}`, `agrinexa_yield_prediction_estate_${estateId}.csv`)}>
            <Download size={14} />Download CSV</button>}</div>} />
      {loading || !data ? <Card><Spinner label="Predicting yield for every block" /></Card> : !data.model ? (
        <Card><Empty title="No yield model yet">Module 2 needs a trained yield model and harvest history before yield can be predicted.</Empty></Card>) : (<>
        <div className="grid g-4" data-testid="yield-kpis">
          <Kpi icon={<Sprout size={18} />} label="Predicted yield (current issues)" value={`${f2(k?.predicted_t_ha_yr)} t/Ha/yr`} hint={`${f3(k?.predicted_t_ha_mo)} t/Ha/mo · healthy ${f2(k?.baseline_t_ha_yr)}`} />
          <Kpi icon={<Lightbulb size={18} />} label="After Block Solutions" value={`${f2(k?.potential_t_ha_yr)} t/Ha/yr`} hint={`${f3(k?.potential_t_ha_mo)} t/Ha/mo`} tone="blue" />
          <Kpi icon={<TrendingUp size={18} />} label="Recoverable gain" value={`+${f2(k?.recoverable_gain_t_ha_yr)} t/Ha/yr`} hint={`≈ ${fmt(k?.recoverable_gain_t_yr, 0)} t FFB / year, whole estate`} tone="amber" />
          <Kpi icon={<TrendingDown size={18} />} label="Blocks losing yield" value={`${k?.blocks_m1_loss} M1 · ${k?.blocks_m2_loss} M2`} hint={`of ${k?.blocks_predicted} predicted blocks`} tone="red" />
        </div>
        <div className="card card-pad" style={{ display: "grid", gap: 10 }}>
          <div className="sol-bar">
            <label className="sol-search"><Search size={15} /><input className="input" placeholder="Search Block ID (e.g. B008)" value={q} onChange={(e) => setQ(e.target.value)} data-testid="yield-search" /></label>
            <div className="sol-pills" role="tablist">
              {([["all", "All"], ["m1", "M1 Pollination Loss"], ["m2", "M2 Nutrition / Climate Loss"], ["high", "High Loss (≥ 20%)"]] as [Filter, string][]).map(([key, label]) => (
                <button key={key} type="button" className={`sol-pill${filter === key ? " on" : ""}`} onClick={() => setFilter(key)} data-testid={`yf-${key}`}>{label} <b>({counts[key]})</b></button>))}
            </div>
            <select className="select sm" style={{ width: "auto", flex: "none" }} value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort" data-testid="yield-sort">
              <option value="gain">Biggest yield gain</option><option value="lowest">Lowest predicted yield</option><option value="code">Block ID</option></select>
          </div>
          <details className="sol-rules"><summary><Info size={14} />How the prediction is made</summary><div>{data.layers_note} Model: <b>{data.model.name}</b>.
            <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
              {data.rules.m1.map((r) => <li key={r.code}><b>M1</b> {r.about} – {r.solution} recovers ~{r.recovery_pct}%</li>)}
              {data.rules.m2.map((r) => <li key={r.code}><b>M2</b> {r.about}: −{r.penalty_pct}% – {r.solution} recovers ~{r.recovery_pct}%</li>)}
              <li><b>M2 (model)</b> leaf imbalance re-scored in the Ridge model with DRIS NBI → {data.rules.nbi_target}; a fertiliser plan recovers ~{data.rules.ridge_recovery_pct}% of that gap</li>
            </ul></div></details>
        </div>
        <Card pad={false}>
          <div className="table-wrap"><table className="table" data-testid="yield-table">
            <thead><tr><th>Block</th><th className="num">Latest actual</th><th className="num">AI predicted</th><th className="num">M1 loss</th><th className="num">M2 loss</th>
              <th className="num">After solutions</th><th className="num">Gain / yr</th><th>Range</th></tr></thead>
            <tbody>{list.map((b) => (
              <tr key={b.block_id} className="click" onClick={() => setOpen(b.block_id)} data-testid="yield-row">
                <td><b>{b.code}</b> {b.severity && <span className={`sev ${b.severity}`} style={{ fontSize: 10, fontWeight: 700, padding: "1px 6px", borderRadius: 5 }}>{b.severity.toUpperCase()}</span>}</td>
                <td className="num">{f3(b.latest_actual_t_ha)}<div className="small muted">{b.latest_period ?? ""}</div></td>
                {b.available ? <>
                  <td className="num"><b>{f3(b.predicted_t_ha_mo)}</b><div className="small muted">{f2(b.predicted_t_ha_yr)} /yr</div></td>
                  <td className="num">{b.m1_loss_t_ha ? <span style={{ color: "var(--bad)" }}>−{f3(b.m1_loss_t_ha)}</span> : <span className="muted">0</span>}</td>
                  <td className="num">{b.m2_loss_t_ha ? <span style={{ color: "var(--warn)" }}>−{f3(b.m2_loss_t_ha)}</span> : <span className="muted">0</span>}</td>
                  <td className="num" style={{ color: "var(--good)" }}><b>{f3(b.potential_t_ha_mo)}</b></td>
                  <td className="num">+{f2(b.recoverable_gain_t_ha_yr)}</td>
                  <td className="small muted">{f2(b.low_t_ha)} – {f2(b.high_t_ha)}</td></>
                  : <td colSpan={6} className="small muted">{b.reason}</td>}
              </tr>))}</tbody>
          </table></div>
          <div className="small muted" style={{ padding: "8px 14px" }}>All yields in t/Ha per month unless marked /yr. Click a block for its breakdown and the what-if simulator.</div>
        </Card>
      </>)}
      {open && estateId && <BlockYield estateId={estateId} blockId={open} horizon={horizon} onClose={() => setOpen(null)} />}
    </div>
  );
}

function DriverList({ title, icon, items, empty }: { title: string; icon: ReactNode; items: Driver[]; empty: string }) {
  return (
    <div style={{ display: "grid", gap: 6, alignContent: "start" }}>
      <b style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>{icon}{title}</b>
      {!items.length ? <span className="small muted">{empty}</span> : items.map((d, i) => (
        <div key={`${d.code}${i}`} className="yd-driver">
          <div><b>{d.measured}</b> <span className={`badge ${d.layer === "ridge" ? "info" : "outline"}`}>{d.layer === "ridge" ? "AI model" : "Rule"}</span>
            <div className="small muted">{d.about} · fix: {d.solution} (~{Math.round(d.recovery_frac * 100)}% back)</div></div>
          <span className="num" style={{ color: "var(--bad)", whiteSpace: "nowrap" }}>−{f3(d.loss_t_ha_mo)}</span>
        </div>))}
    </div>
  );
}

function BlockYield({ estateId, blockId, horizon, onClose }: { estateId: number; blockId: number; horizon: number; onClose(): void }) {
  const { data, error } = useLoad(() => api<Detail>(`/api/yield/blocks/${blockId}?estate_id=${estateId}&horizon=${horizon}`), [blockId, horizon]);
  const p = data?.prediction;
  const [s, setS] = useState({ assisted_pollination_applied: false, fertiliser_applied: false, moisture_conservation_applied: false, leaf_refresh: false,
    rain_delta_pct: 0, nbi_delta: 0, horizon_months: horizon, harvest_recovery_pct: 100 });
  const [sim, setSim] = useState<Sim | null>(null); const [simErr, setSimErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!p?.available) return;
    let live = true; setBusy(true);
    const t = setTimeout(() => {
      api<Sim>("/api/yield/simulate", { method: "POST", json: { estate_id: estateId, block_id: blockId, ...s } })
        .then((r) => { if (live) { setSim(r); setSimErr(null); } }).catch((e) => live && setSimErr(e.message)).finally(() => live && setBusy(false));
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [s, p?.available, blockId, estateId]);
  const bars = p?.available ? [
    ["Latest actual", p.latest_actual_t_ha, "var(--ink-3)"], ["Healthy (no issues)", p.baseline_t_ha_mo, "var(--brand)"],
    ["AI predicted (current issues)", p.predicted_t_ha_mo, "var(--bad)"], ["After Block Solutions", p.potential_t_ha_mo, "var(--good)"],
  ] as [string, number | null | undefined, string][] : [];
  const max = Math.max(0.01, ...bars.map((b) => b[1] ?? 0));
  const tog = (key: keyof typeof s) => setS((o) => ({ ...o, [key]: !o[key] }));
  return (
    <Modal title={`Block ${p?.code ?? ""} · Yield prediction`} onClose={onClose} wide>
      {error ? <ErrorBox msg={error} /> : !data || !p ? <Spinner /> : !p.available ? <Empty title="No prediction">{p.reason}</Empty> : (
        <div className="grid" style={{ gap: 14 }} data-testid="yield-detail">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <Link className="btn sm primary" to={`/simulator?block_id=${blockId}`} data-testid="yield-to-m3"><Lightbulb size={14} />View M3 Solutions</Link>
            <Link className="btn sm" to={`/simulator?block_id=${blockId}`}><ClipboardPlus size={14} />Assign Task (M4)</Link>
            <span className="small muted" style={{ marginLeft: "auto", alignSelf: "center" }}>{p.primary_issue}</span>
          </div>
          <div className="yd-bars">{bars.map(([label, v, c]) => (
            <div key={label} className="yd-bar"><span>{label}</span><div><i style={{ width: `${((v ?? 0) / max) * 100}%`, background: c }} /></div><b>{f3(v)}</b></div>))}
            <div className="small muted">t/Ha/month · range {f2(p.low_t_ha)} – {f2(p.high_t_ha)} (model error band) · yearly: predicted {f2(p.predicted_t_ha_yr)} → after solutions {f2(p.potential_t_ha_yr)} t/Ha/yr (+{f2(p.recoverable_gain_t_ha_yr)})</div>
          </div>
          {data.history.length > 1 && <AreaChart label="Harvest history" unit=" t/Ha" height={150} data={data.history.map((h) => ({ label: h.period.slice(2), value: h.t_ha }))} />}
          <div className="grid g-2" style={{ gap: 16 }}>
            <DriverList title="M1 pollination issues" icon={<Flower2 size={15} />} items={p.m1_drivers ?? []} empty="No pollination problem measured." />
            <DriverList title="M2 nutrition & climate issues" icon={<Leaf size={15} />} items={p.m2_drivers ?? []} empty="No nutrition or climate problem measured." />
          </div>
          {(p.info_drivers?.length ?? 0) > 0 && <div className="small muted">{p.info_drivers!.map((d) => d.label).join("; ")} – already part of the harvest history the model forecasts from, so no extra penalty.</div>}
          {p.ridge_note && <div className="notice amber small"><Info size={14} />{p.ridge_note}</div>}
          <div className="notice small"><Info size={14} /><div>{data.layers_note}</div></div>

          <div className="yd-sim" data-testid="yield-sim">
            <b>Simulate recovery</b>
            <div className="yd-sim-grid">
              <label className="yd-check"><input type="checkbox" checked={s.assisted_pollination_applied} onChange={() => tog("assisted_pollination_applied")} data-testid="sim-poll" />Assisted pollination</label>
              <label className="yd-check"><input type="checkbox" checked={s.fertiliser_applied} onChange={() => tog("fertiliser_applied")} data-testid="sim-fert" />Fertiliser / lime plan</label>
              <label className="yd-check"><input type="checkbox" checked={s.moisture_conservation_applied} onChange={() => tog("moisture_conservation_applied")} />Moisture conservation / drainage</label>
              <label className="yd-check"><input type="checkbox" checked={s.leaf_refresh} onChange={() => tog("leaf_refresh")} />New leaf test (refresh)</label>
              <label className="field"><span>Rainfall change: {s.rain_delta_pct > 0 ? "+" : ""}{s.rain_delta_pct}%</span>
                <input type="range" min={-50} max={50} step={5} value={s.rain_delta_pct} onChange={(e) => setS({ ...s, rain_delta_pct: Number(e.target.value) })} /></label>
              <label className="field"><span>Improve leaf balance (DRIS NBI): {s.nbi_delta}</span>
                <input type="range" min={-200} max={0} step={10} value={s.nbi_delta} onChange={(e) => setS({ ...s, nbi_delta: Number(e.target.value) })} data-testid="sim-nbi" /></label>
              <label className="field"><span>Horizon: {s.horizon_months} month{s.horizon_months > 1 ? "s" : ""}</span>
                <input type="range" min={1} max={6} value={s.horizon_months} disabled={data.mode !== "monthly"} onChange={(e) => setS({ ...s, horizon_months: Number(e.target.value) })} /></label>
              <label className="field"><span>Harvest round recovery: {s.harvest_recovery_pct}%</span>
                <input type="range" min={80} max={100} value={s.harvest_recovery_pct} onChange={(e) => setS({ ...s, harvest_recovery_pct: Number(e.target.value) })} /></label>
            </div>
            {simErr ? <div className="badge warn" style={{ whiteSpace: "normal" }}>{simErr}</div> : sim && (
              <div className="yd-sim-out" data-testid="sim-result" style={{ opacity: busy ? 0.6 : 1 }}>
                <span>Now <b>{f3(sim.current_predicted_t_ha_mo)}</b></span><ArrowRight size={16} />
                <span>With this plan <b style={{ color: sim.change_t_ha_mo >= 0 ? "var(--good)" : "var(--bad)" }} data-testid="sim-value">{f3(sim.simulated_t_ha_mo)}</b> t/Ha/mo</span>
                <span className={`badge ${sim.change_t_ha_yr >= 0 ? "good" : "bad"}`}>{sim.change_t_ha_yr >= 0 ? "+" : ""}{f2(sim.change_t_ha_yr)} t/Ha/yr</span>
                <span className="small muted">range {f2(sim.low_t_ha_mo)} – {f2(sim.high_t_ha_mo)} · AI model part {sim.ridge_change_pct >= 0 ? "+" : ""}{fmt(sim.ridge_change_pct, 1)}%</span>
              </div>)}
          </div>
        </div>)}
    </Modal>
  );
}
