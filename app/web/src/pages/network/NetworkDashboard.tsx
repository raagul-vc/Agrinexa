import { Fragment, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Activity, AlertTriangle, Boxes, Brain, Cpu, Download, FileText, FlaskConical, Flower2, GitMerge, Info, Network, Plus, Radio,
  ScanSearch, ShieldCheck, Trash2, Upload,
} from "lucide-react";
import { api, download } from "../../api";
import { useAuth, useEstate, useLoad, useToast } from "../../state";
import { DataBadge, Empty, ErrorBox, Kpi, Modal, PageHead, Spinner, fmt, fmtDate, human } from "../../ui";

// ---------------------------------------------------------------- API types
const NUTRIENTS = ["N", "P", "K", "Ca", "Mg"] as const;
type Share = Record<(typeof NUTRIENTS)[number], number>;
interface Pooling { compatible: boolean; reason: string; schema: string | null; monthly_rows: number }
interface LeafProfile { blocks_sampled: number; years: [number, number]; most_limiting_share: Share; low_share: Share; dominant_limiting: string | null }
interface EstateCard {
  id: number; name: string; region: string; data_class: string; blocks: number; yield_mode: "monthly" | "annual" | "nutrient_only" | "pollination_only" | "empty";
  m1: { captures: number; tags: number; census_visits: number; bunch_analyses: number; mean_fruit_set_pct: number | null };
  m2: { monthly_rows: number; annual_rows: number; unit: string | null; years: [number, number] | null; median_yield: number | null; median_period: string | null;
    median_n: number; leaf_labs: number; soil_labs: number; treatments: number; treatment_focus: { focus: string; count: number; share: number }[]; leaf_profile: LeafProfile | null };
  m3: { saved_scenarios: number };
  m4: { open_reports: number; active_inspections: number; verified_inspections: number; hit_rate: number | null; hit_rate_n: number };
  m5: { edge_nodes: number };
  pooling: Pooling; open_modules: string[];
}
interface Overview {
  real: EstateCard[]; non_real: EstateCard[]; real_totals: Record<string, number>;
  yield_by_unit: Record<string, { estate_id: number; name: string; median_yield: number | null; period: string | null; n: number }[]>;
  dris_matrix: ({ estate_id: number; name: string } & LeafProfile)[]; pooling: { compatible: number[]; note: string }; notes: string[];
}
interface Metrics { n: number; mae: number; rmse: number; r2: number; bias: number; within_0_30_t_ha: number; within_0_50_t_ha: number }
interface Round {
  id: number; round_name: string; schema_mode: string; estate_ids: number[]; total_samples: number; alpha: number; weights_sha256: string;
  max_diff_vs_pooled: number | null; status: string; model_version_id: number | null; model_name: string | null; model_lifecycle: string | null;
  created_by: string | null; created_at: string; notes: string;
  metrics: { federated_holdout: Metrics; pooled_holdout: Metrics; single_estate: boolean; message_floats_per_estate: number; features: number;
    per_estate: { estate_id: number; name: string; train_rows: number; holdout_rows: number; holdout_from: string; federated: Metrics; local_only: Metrics }[] };
}
interface FileFacts { file: string; size_bytes: number; size_kb: number; size_mb: number; sha256: string; modified_at: string }
interface Tier { supported: boolean; note: string }
interface Pkg {
  key: string; feature: "feature1" | "feature2"; kind?: "monthly" | "annual"; available: boolean; model_name: string; file: FileFacts | null; runtime: string;
  unit?: string; features?: number; parameters?: number; architecture?: string; thresholds?: Record<string, unknown>;
  server_processing?: { n: number; median_s: number; note: string } | null; loaded_in_server?: boolean; limitations?: string[]; tiers: Record<string, Tier>;
}
interface Bench {
  measured_at: string; scope: string; by: string; host: { machine: string; processor: string; system: string; python: string; numpy: string };
  ridge: { kind: string; available: boolean; features?: number; repeats?: number; single_median_us?: number; single_p95_us?: number; batch_1000_ms?: number }[];
  detector: { loaded_in_server: boolean; model: string | null; note: string };
}
interface Packages { packages: Pkg[]; last_benchmark: Bench | null; notes: string[] }
interface Node {
  id: number; estate_id: number; estate: string; data_class: string; block_id: number | null; block: string | null; node_code: string; device_tier: string;
  status: "registered" | "online" | "stale" | "offline"; assigned_feature: string | null; assigned_model_name: string | null; assigned_model_sha256: string | null;
  assigned_at: string | null; last_heartbeat_at: string | null; heartbeat_label: string | null; reported_latency_ms: number | null; reported_fps: number | null;
  offline_queue_count: number; model_mismatch: boolean; reported_by: string | null; notes: string;
}

const TIERS = ["jetson_nano", "rpi_cpu", "android_field", "camera_gateway"];
const MODE_LABEL: Record<string, string> = { monthly: "Monthly yield", annual: "Annual cohorts", nutrient_only: "Nutrient labs only", pollination_only: "Pollination only", empty: "No data yet" };
const NODE_TONE: Record<string, string> = { online: "good", stale: "warn", offline: "bad", registered: "" };
const pctTxt = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const sci = (v: number | null) => (v == null ? "–" : v === 0 ? "0" : v.toExponential(1));
const short = (s: string | null | undefined) => (s ? `${s.slice(0, 12)}…` : "–");
const size = (f: FileFacts | null) => (!f ? "missing" : f.size_mb >= 1 ? `${fmt(f.size_mb, 2)} MB` : `${fmt(f.size_kb, 1)} KB`);

type TabKey = "matrix" | "federated" | "edge";

export default function NetworkDashboard() {
  const [sp, setSp] = useSearchParams();
  const tab = (sp.get("tab") as TabKey) || "matrix";
  const setTab = (t: TabKey) => { const n = new URLSearchParams(sp); n.set("tab", t); setSp(n, { replace: true }); };
  const ov = useLoad(() => api<Overview>("/api/feature5/overview"), []);
  const o = ov.data;
  const nodes = o ? [...o.real, ...o.non_real].reduce((a, e) => a + e.m5.edge_nodes, 0) : null;
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><Network size={14} /> Module 5</>} title="Plantation Network"
        sub="Compare estates on the same footing, learn one yield model across estates without sharing raw rows, and package models for field devices." />
      <div className="grid g-4">
        <Kpi icon={<Boxes size={18} />} label="Real estates" value={fmt(o?.real.length)} hint={o ? `${o.non_real.length} demo / test listed separately` : undefined} />
        <Kpi icon={<GitMerge size={18} />} tone="blue" label="Can pool (monthly schema)" value={fmt(o?.pooling.compatible.length)} hint="real estates only" />
        <Kpi icon={<Brain size={18} />} tone="amber" label="Leaf & soil labs (real)" value={o ? fmt(o.real_totals.leaf_labs + o.real_totals.soil_labs) : "–"}
          hint={o ? `${fmt(o.real_totals.treatments)} treatments logged` : undefined} />
        <Kpi icon={<Radio size={18} />} label="Edge nodes registered" value={fmt(nodes)} hint="telemetry only as reported" />
      </div>
      <div className="seg" role="tablist" style={{ flexWrap: "wrap", alignSelf: "start" }}>
        {([["matrix", "Cross-Estate Matrix"], ["federated", "Federated Learning"], ["edge", "Edge Nodes & Deployment"]] as [TabKey, string][])
          .map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      {ov.error ? <ErrorBox msg={ov.error} /> : !o ? <Spinner /> : <>
        {tab === "matrix" && <Matrix o={o} />}
        {tab === "federated" && <Federated o={o} />}
        {tab === "edge" && <Edge o={o} onChanged={ov.reload} />}
      </>}
    </div>
  );
}

// ---------------------------------------------------------------- 1. cross-estate matrix
function Stat({ label, value }: { label: string; value: ReactNode }) {
  return <div style={{ display: "flex", justifyContent: "space-between", gap: 8, fontSize: 13 }}><span className="muted">{label}</span><b className="num">{value}</b></div>;
}

const MOD_LINKS: Record<string, { label: string; to: string; icon: typeof Brain }> = {
  m1: { label: "M1", to: "/pollination", icon: Flower2 }, m2: { label: "M2", to: "/learning", icon: Brain },
  m3: { label: "M3", to: "/simulator", icon: FlaskConical }, m4: { label: "M4", to: "/inspection", icon: ScanSearch },
};
const MOD_TITLE: Record<string, string> = { m1: "Pollination Intelligence", m2: "Self-Learning Intelligence", m3: "Scenario Simulator", m4: "Inspection Agent" };
const KIND_BADGE: Record<string, string> = { monthly: "Monthly yield", annual: "Annual cohorts", nutrient_only: "Nutrient labs", pollination_only: "Pollination", empty: "No data" };
const POOL_SHORT = (p: Pooling) => p.compatible ? "Pool-ready"
  : p.reason.startsWith("annual") ? "Annual schema" : p.reason.startsWith("no monthly") ? "No yield data"
  : p.reason.includes("excluded") ? "Excluded (demo)" : p.reason.startsWith("only") ? "Too few months" : p.reason;

function useOpen() {
  const { setEstateId } = useEstate();
  const nav = useNavigate();
  return (id: number, to: string) => { setEstateId(id); nav(to); };
}

function OpenButtons({ e, only }: { e: EstateCard; only?: string[] }) {
  const open = useOpen();
  const mods = (e.open_modules ?? []).filter((m) => !only || only.includes(m));
  return (
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
      {mods.map((m) => { const L = MOD_LINKS[m]; return (
        <button key={m} className="btn sm" title={`Open ${e.name} in ${MOD_TITLE[m]}`} aria-label={`Open ${e.name} in ${MOD_TITLE[m]}`}
          onClick={() => open(e.id, L.to)}><L.icon size={13} />{L.label}</button>); })}
      {!only && <button className="btn sm ghost" title={`Executive dossier for ${e.name}`} aria-label={`Open executive dossier for ${e.name}`}
        onClick={() => open(e.id, "/report")}><FileText size={13} />Dossier</button>}
    </div>
  );
}

function Chips({ items, empty }: { items: (string | false | null | undefined)[]; empty: string }) {
  const shown = items.filter(Boolean) as string[];
  if (!shown.length) return <span className="small muted">{empty}</span>;
  return <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>{shown.map((t) => <span key={t} className="badge outline">{t}</span>)}</div>;
}

function yieldCell(e: EstateCard) {
  if (e.m2.median_yield == null) return <span className="small muted">No yield records</span>;
  const annual = e.m2.unit === "t/Ha/yr";
  const period = annual ? e.m2.median_period : e.m2.median_period?.slice(0, 4) === e.m2.median_period?.slice(-7, -3) ? e.m2.median_period?.slice(0, 4) : e.m2.median_period;
  return (
    <div>
      <b className="num" style={{ fontSize: 18 }}>{fmt(e.m2.median_yield, annual ? 2 : 3)}</b> <span className="small">{e.m2.unit}</span>
      <div className="small muted">median · {e.m2.median_n} {annual ? "cohorts" : "block-months"}, {period}</div>
    </div>
  );
}

function agronomy(e: EstateCard) {
  const m = e.m2;
  return [m.leaf_labs > 0 && `${fmt(m.leaf_labs)} leaf`, m.soil_labs > 0 && `${fmt(m.soil_labs)} soil`,
    m.treatments > 0 && `${fmt(m.treatments)} fert logs`, m.leaf_profile?.dominant_limiting && `Limiting: ${m.leaf_profile.dominant_limiting}`];
}

function activity(e: EstateCard) {
  return [e.m1.captures > 0 && `${fmt(e.m1.captures)} captures`, e.m1.tags > 0 && `${fmt(e.m1.tags)} tags`,
    e.m1.mean_fruit_set_pct != null && `${fmt(e.m1.mean_fruit_set_pct, 1)}% fruit set`,
    e.m3.saved_scenarios > 0 && `${fmt(e.m3.saved_scenarios)} scenarios`,
    e.m4.open_reports > 0 && `${fmt(e.m4.open_reports)} open reports`,
    e.m4.active_inspections > 0 && `${fmt(e.m4.active_inspections)} active inspections`,
    e.m4.verified_inspections > 0 && `${fmt(e.m4.verified_inspections)} verified`,
    e.m5.edge_nodes > 0 && `${fmt(e.m5.edge_nodes)} edge node${e.m5.edge_nodes === 1 ? "" : "s"}`];
}

function Swatch({ soft, label }: { soft?: boolean; label: string }) {
  return <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
    <span style={{ width: 12, height: 12, borderRadius: 3, background: "var(--series-1)", opacity: soft ? 0.4 : 1 }} />{label}</span>;
}

function Bar({ v, soft }: { v: number; soft?: boolean }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      <div style={{ flex: 1, height: 8, borderRadius: 4, background: "var(--surface-3)" }}>
        <div style={{ width: `${Math.min(100, v * 100)}%`, height: "100%", borderRadius: 4, background: "var(--series-1)", opacity: soft ? 0.4 : 1 }} />
      </div>
      <b className="small num" style={{ width: 36, textAlign: "right" }}>{pctTxt(v)}</b>
    </div>
  );
}

function Matrix({ o }: { o: Overview }) {
  return (
    <div className="grid" style={{ gap: 18 }}>
      <section className="card">
        <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}><h3><Boxes size={16} />Cross-Estate Overview</h3>
          <span className="sub">real estates · yields compared only within the same unit</span></div>
        <div className="table-wrap"><table className="t xm">
          <thead><tr><th>Estate</th><th>Yield baseline</th><th>Agronomy &amp; soil (M2)</th><th>Live activity (M1 · M3 · M4 · M5)</th><th>FedRidge</th><th>Open</th></tr></thead>
          <tbody>{o.real.map((e) => (
            <tr key={e.id}>
              <td data-label="Estate" title={e.region ? `Region: ${e.region}` : undefined}>
                <b>{e.name}</b><div className="small muted">{fmt(e.blocks)} blocks</div>
                <span className="badge brand" style={{ marginTop: 4 }}>{KIND_BADGE[e.yield_mode]}</span></td>
              <td data-label="Yield baseline">{yieldCell(e)}</td>
              <td data-label="Agronomy & soil"><Chips items={agronomy(e)} empty="No lab or treatment records" /></td>
              <td data-label="Live activity"><Chips items={activity(e)} empty="No field logs yet" /></td>
              <td data-label="FedRidge"><span className={`badge ${e.pooling.compatible ? "good" : ""}`} title={e.pooling.reason}>
                {e.pooling.compatible && <GitMerge size={12} />}{POOL_SHORT(e.pooling)}</span></td>
              <td data-label="Open"><OpenButtons e={e} /></td>
            </tr>))}</tbody>
        </table></div>
      </section>

      {o.non_real.map((e) => (
        <section key={e.id} className="card card-pad demo-strip" title={e.region ? `Region: ${e.region}` : undefined}>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", flex: "1 1 320px" }}>
            <b>{e.name}</b><DataBadge c={e.data_class} />
            <span className="small">{[`${fmt(e.blocks)} blocks`, ...(activity(e).filter(Boolean) as string[])].join(" · ")}</span>
            <span className="small muted">— excluded from real-estate totals &amp; FedRidge</span>
          </div>
          <OpenButtons e={e} only={["m1", "m4"]} />
        </section>))}

      <section className="card">
        <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}><h3><Brain size={16} />DRIS nutrient alignment</h3>
          <span className="sub" style={{ display: "flex", gap: 14, flexWrap: "wrap" }}><Swatch label="Most limiting %" /><Swatch soft label="Blocks rated low %" /></span></div>
        <div className="card-body grid" style={{ gap: 16 }}>
          {!o.dris_matrix.length ? <Empty title="No leaf labs in any real estate" /> :
            <div className="grid g-2" style={{ gap: 16 }}>{o.dris_matrix.map((d) => (
              <div key={d.estate_id} style={{ display: "grid", gap: 10, padding: 14, borderRadius: 12, border: "1px solid var(--line)" }}>
                <div><b>{d.name}</b> <span className="small muted">· latest leaf lab of {d.blocks_sampled} blocks · {d.years[0] === d.years[1] ? d.years[0] : `${d.years[0]}–${d.years[1]}`}</span></div>
                {NUTRIENTS.map((n) => (
                  <div key={n} style={{ display: "grid", gridTemplateColumns: "34px 1fr", gap: 10, alignItems: "center" }}>
                    <b style={{ color: d.dominant_limiting === n ? "var(--brand-2)" : undefined }}>{n}</b>
                    <div style={{ display: "grid", gap: 4 }}><Bar v={d.most_limiting_share[n]} /><Bar v={d.low_share[n]} soft /></div>
                  </div>))}
              </div>))}</div>}
          {o.real.some((e) => e.m2.treatments) && <div>
            <div className="small" style={{ fontWeight: 600, marginBottom: 6 }}>Treatment focus mix (logged fertiliser)</div>
            <div style={{ display: "grid", gap: 8 }}>{o.real.filter((e) => e.m2.treatments).map((e) => (
              <div key={e.id} style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                <b className="small" style={{ minWidth: 64 }}>{e.name}</b>
                {e.m2.treatment_focus.map((t) => <span key={t.focus} className="badge outline">{t.focus} · {pctTxt(t.share)}</span>)}
                <span className="small muted">of {fmt(e.m2.treatments)}</span>
              </div>))}</div>
          </div>}
        </div>
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- 2. federated learning
function MetricCells({ m }: { m: Metrics }) {
  return <><td className="num">{fmt(m.mae, 4)}</td><td className="num">{fmt(m.rmse, 4)}</td><td className="num">{fmt(m.r2, 3)}</td><td className="num">{pctTxt(m.within_0_50_t_ha)}</td></>;
}

function RoundResult({ r }: { r: Round }) {
  const m = r.metrics;
  return (
    <section className="card">
      <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}><h3><GitMerge size={16} />Round {r.round_name}</h3>
        <span className={`badge ${r.status === "promoted" ? "good" : "info"}`}>{r.status === "promoted" ? `Saved as candidate · ${r.model_name}` : "Preview"}</span></div>
      <div className="card-body grid" style={{ gap: 14 }}>
        {m.single_estate && <div className="notice amber"><AlertTriangle size={16} /><div>{r.notes}</div></div>}
        <div className="grid g-4">
          <Kpi icon={<Boxes size={18} />} label="Training rows (all estates)" value={fmt(r.total_samples)} hint={`${m.features} features · alpha ${r.alpha}`} />
          <Kpi icon={<ShieldCheck size={18} />} tone="blue" label="Max |weight diff| vs pooled fit" value={sci(r.max_diff_vs_pooled)} hint="0 means exact" />
          <Kpi icon={<Activity size={18} />} label="Held-out MAE (t/Ha/mo)" value={fmt(m.federated_holdout.mae, 4)} hint={`${m.federated_holdout.n} newest block-months`} />
          <Kpi icon={<Upload size={18} />} tone="amber" label="Numbers sent per estate" value={fmt(m.message_floats_per_estate)} hint="aggregates only, no rows" />
        </div>
        <div className="table-wrap"><table className="t">
          <thead><tr><th>Held-out evaluation</th><th className="num">MAE</th><th className="num">RMSE</th><th className="num">R²</th><th className="num">±0.50</th></tr></thead>
          <tbody>
            <tr><td><b>FedRidge</b> (all estates)</td><MetricCells m={m.federated_holdout} /></tr>
            <tr><td>Centralised pooled Ridge (check)</td><MetricCells m={m.pooled_holdout} /></tr>
            {m.per_estate.map((p) => <Fragment key={p.estate_id}>
              <tr><td>{p.name} · FedRidge <span className="small muted">({p.train_rows} train / {p.holdout_rows} held out from {p.holdout_from})</span></td><MetricCells m={p.federated} /></tr>
              <tr><td>{p.name} · its own local model</td><MetricCells m={p.local_only} /></tr>
            </Fragment>)}
          </tbody>
        </table></div>
        <div className="small muted">Weights SHA-256 {r.weights_sha256}. Each estate builds its rows from its own data (its own age-peer medians, weather and leaf labs) and holds out its newest 20% of months.</div>
      </div>
    </section>
  );
}

function Federated({ o }: { o: Overview }) {
  const { can } = useAuth();
  const toast = useToast();
  const manager = can("admin", "manager", "agronomist");
  const admin = can("admin");
  const [sel, setSel] = useState<number[]>(o.pooling.compatible);
  const [alpha, setAlpha] = useState(10);
  const [busy, setBusy] = useState(false);
  const [last, setLast] = useState<Round | null>(null);
  const hist = useLoad(() => api<Round[]>("/api/feature5/federated/rounds"), []);
  const run = async (promote: boolean) => {
    if (promote && !window.confirm("Save this FedRidge model as a CANDIDATE in Module 2? It is never activated automatically.")) return;
    setBusy(true);
    try {
      const r = await api<Round>("/api/feature5/federated/run", { method: "POST", json: { estate_ids: sel, alpha, promote } });
      setLast(r); hist.reload(); toast(promote ? `Candidate saved: ${r.model_name}` : "Preview round finished");
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <div className="grid" style={{ gap: 18 }}>
      <div className="notice"><Info size={16} /><div>
        <b>How FedRidge works.</b> Each estate computes, on its own rows, the count, feature sums, X<sup>T</sup>X and X<sup>T</sup>y (centred on the shared mean)
        and sends only those aggregates. Solving Ridge on the summed aggregates gives exactly the same weights as fitting on all rows together;
        every round measures that difference. Only real estates with the monthly Ridge schema can join; annual cohorts (t/Ha/yr) and demo data cannot.</div></div>
      <section className="card">
        <div className="card-head"><h3><GitMerge size={16} />New round</h3></div>
        <div className="card-body grid" style={{ gap: 12 }}>
          {[...o.real, ...o.non_real].map((e) => (
            <label key={e.id} style={{ display: "flex", gap: 10, alignItems: "center", opacity: e.pooling.compatible ? 1 : 0.6, flexWrap: "wrap" }}>
              <input type="checkbox" disabled={!e.pooling.compatible || !manager} checked={sel.includes(e.id)}
                onChange={(ev) => setSel(ev.target.checked ? [...sel, e.id] : sel.filter((x) => x !== e.id))} />
              <b>{e.name}</b> <DataBadge c={e.data_class} />
              <span className="small muted">{e.pooling.compatible ? `${fmt(e.pooling.monthly_rows)} mature block-months` : e.pooling.reason}</span>
            </label>))}
          {o.pooling.compatible.length === 1 && <div className="notice amber"><AlertTriangle size={16} /><div>Only one real estate has the monthly schema, so a round is a single-estate local baseline. Add a second monthly real estate to test true cross-estate pooling.</div></div>}
          <div style={{ display: "flex", gap: 10, alignItems: "end", flexWrap: "wrap" }}>
            <label className="field" style={{ width: 140 }}><span>Ridge alpha</span><input className="input" type="number" min={0.01} max={1000} step="any" value={alpha}
              disabled={!manager} onChange={(e) => setAlpha(Number(e.target.value))} /></label>
            {manager ? <>
              <button className="btn primary" disabled={busy || !sel.length} onClick={() => run(false)}>Run preview</button>
              {admin && <button className="btn" disabled={busy || !sel.length} onClick={() => run(true)}><ShieldCheck size={15} />Save candidate model</button>}
            </> : <span className="small muted">A manager, agronomist or admin runs rounds; only an admin can save a candidate.</span>}
          </div>
        </div>
      </section>
      {last && <RoundResult r={last} />}
      <section className="card">
        <div className="card-head"><h3>Round history</h3></div>
        {hist.error ? <ErrorBox msg={hist.error} /> : !hist.data ? <Spinner /> : !hist.data.length ? <Empty title="No rounds yet" /> :
          <div className="table-wrap"><table className="t">
            <thead><tr><th>When</th><th>Estates</th><th className="num">Rows</th><th className="num">Held-out MAE</th><th className="num">|Δw| vs pooled</th><th>Status</th><th>By</th></tr></thead>
            <tbody>{hist.data.map((r) => (
              <tr key={r.id} style={{ cursor: "pointer" }} onClick={() => setLast(r)}>
                <td>{fmtDate(r.created_at)}</td>
                <td>{r.metrics.per_estate.map((p) => p.name).join(", ")}</td>
                <td className="num">{fmt(r.total_samples)}</td><td className="num">{fmt(r.metrics.federated_holdout.mae, 4)}</td>
                <td className="num">{sci(r.max_diff_vs_pooled)}</td>
                <td><span className={`badge ${r.status === "promoted" ? "good" : "info"}`}>{r.status === "promoted" ? `candidate${r.model_lifecycle && r.model_lifecycle !== "candidate" ? ` → ${r.model_lifecycle}` : ""}` : "preview"}</span></td>
                <td>{r.created_by}</td>
              </tr>))}</tbody>
          </table></div>}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- 3. edge nodes & deployment
function PackageCard({ p }: { p: Pkg }) {
  const toast = useToast();
  const title = p.feature === "feature1" ? "M1 inflorescence detector" : p.kind === "annual" ? "M2 annual cohort Ridge" : "M2 monthly yield Ridge";
  const fname = p.feature === "feature1" ? "agrinexa_feature1_manifest.json" : `agrinexa_feature2_${p.kind}_manifest.json`;
  const url = `/api/feature5/edge/manifest?feature=${p.feature}${p.kind ? `&kind=${p.kind}` : ""}`;
  return (
    <section className="card card-pad" style={{ display: "grid", gap: 10, alignContent: "start" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
        <h3 style={{ fontSize: 15 }}>{title}</h3>
        <span className={`badge ${p.available ? "good" : "bad"}`}>{p.available ? size(p.file) : "file missing"}</span>
      </div>
      <div className="small muted" style={{ wordBreak: "break-all" }}>{p.model_name}{p.file && ` · ${p.file.file}`}</div>
      {p.file && <div className="small" style={{ wordBreak: "break-all" }} title={p.file.sha256}><b>SHA-256</b> <span className="num">{p.file.sha256}</span></div>}
      <div style={{ display: "grid", gap: 4 }}>
        <Stat label="Runtime" value={<span style={{ fontWeight: 500 }}>{p.runtime}</span>} />
        {p.parameters != null && <Stat label="Parameters (weights + bias)" value={fmt(p.parameters)} />}
        {p.unit && <Stat label="Output unit" value={p.unit} />}
        {p.thresholds && "image_score_threshold" in p.thresholds && <Stat label="Score threshold (from validation)" value={String(p.thresholds.image_score_threshold)} />}
        {p.feature === "feature1" && <Stat label="Server time per capture" value={p.server_processing ? `${fmt(p.server_processing.median_s, 2)} s median (n=${p.server_processing.n})` : "no analysed captures yet"} />}
      </div>
      <div style={{ display: "grid", gap: 4 }}>
        {Object.entries(p.tiers).map(([t, v]) => (
          <div key={t} className="small" title={v.note} style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <span className={`badge ${v.supported ? "good" : ""}`} style={{ minWidth: 104 }}>{human(t)}</span><span className="muted">{v.supported ? "supported" : "not supported"}</span>
          </div>))}
      </div>
      {p.feature === "feature1" && <div className="small muted">{p.server_processing?.note}</div>}
      <button className="btn sm" disabled={!p.available} onClick={() => download(url, fname).catch((e) => toast(e.message, true))}><Download size={14} />Edge manifest (JSON)</button>
    </section>
  );
}

function Edge({ o, onChanged }: { o: Overview; onChanged(): void }) {
  const { can } = useAuth();
  const toast = useToast();
  const manager = can("admin", "manager", "agronomist");
  const pk = useLoad(() => api<Packages>("/api/feature5/edge/packages"), []);
  const nodes = useLoad(() => api<Node[]>("/api/feature5/nodes"), []);
  const [modal, setModal] = useState<{ kind: "register" } | { kind: "assign" | "heartbeat"; node: Node } | null>(null);
  const [busy, setBusy] = useState(false);
  const refresh = () => { nodes.reload(); onChanged(); };
  const bench = async () => {
    setBusy(true);
    try { await api<Bench>("/api/feature5/edge/benchmark", { method: "POST" }); pk.reload(); toast("Benchmark recorded"); }
    catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  const del = async (n: Node) => {
    if (!window.confirm(`Delete edge node ${n.node_code}? Its heartbeat history is removed.`)) return;
    try { await api(`/api/feature5/nodes/${n.id}`, { method: "DELETE" }); toast("Node deleted"); refresh(); } catch (e: any) { toast(e.message, true); }
  };
  const b = pk.data?.last_benchmark;
  return (
    <div className="grid" style={{ gap: 18 }}>
      {pk.error ? <ErrorBox msg={pk.error} /> : !pk.data ? <Spinner /> : <>
        <div className="grid g-3">{pk.data.packages.map((p) => <PackageCard key={p.key} p={p} />)}</div>
        <div className="notice"><Info size={16} /><div>{pk.data.notes.join(" ")}</div></div>
        <section className="card">
          <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}><h3><Cpu size={16} />CPU benchmark (Ridge packages)</h3>
            {manager && <button className="btn sm primary" disabled={busy} onClick={bench}>{busy ? "Running…" : "Run CPU benchmark"}</button>}</div>
          <div className="card-body">
            {!b ? <Empty title="No benchmark recorded yet">{manager ? "Run one to time the Ridge models with NumPy on this server." : "A manager, agronomist or admin can run one."}</Empty> : <div className="grid" style={{ gap: 10 }}>
              <div className="small muted">{b.scope}. {b.host.processor} · {b.host.system} · Python {b.host.python} · NumPy {b.host.numpy} · by {b.by} on {fmtDate(b.measured_at)}</div>
              <div className="table-wrap"><table className="t">
                <thead><tr><th>Package</th><th className="num">Features</th><th className="num">Median / forecast</th><th className="num">p95</th><th className="num">1,000 forecasts</th></tr></thead>
                <tbody>{b.ridge.map((r) => <tr key={r.kind}><td>M2 {r.kind} Ridge</td>{r.available
                  ? <><td className="num">{r.features}</td><td className="num">{fmt(r.single_median_us, 1)} µs</td><td className="num">{fmt(r.single_p95_us, 1)} µs</td><td className="num">{fmt(r.batch_1000_ms, 2)} ms</td></>
                  : <td colSpan={4} className="muted">model file missing</td>}</tr>)}</tbody>
              </table></div>
              <div className="small muted">Detector: {b.detector.loaded_in_server ? `${b.detector.model} loaded in the server` : "not loaded in the server"} · {b.detector.note}.</div>
            </div>}
          </div>
        </section>
      </>}

      <section className="card">
        <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}><h3><Radio size={16} />Edge nodes</h3>
          {manager && <button className="btn sm primary" onClick={() => setModal({ kind: "register" })}><Plus size={14} />Register node</button>}</div>
        {nodes.error ? <ErrorBox msg={nodes.error} /> : !nodes.data ? <Spinner /> : !nodes.data.length
          ? <Empty title="No edge nodes registered">Register a Jetson, Raspberry Pi, Android field phone or camera gateway, assign it a packaged model, and its heartbeats appear here.</Empty> :
          <div className="table-wrap"><table className="t">
            <thead><tr><th>Node</th><th>Estate · block</th><th>Tier</th><th>Status</th><th>Assigned model</th><th>Last heartbeat</th><th className="num">Reported latency · FPS</th><th className="num">Queue</th><th /></tr></thead>
            <tbody>{nodes.data.map((n) => (
              <tr key={n.id}>
                <td><b>{n.node_code}</b>{n.notes && <div className="small muted">{n.notes}</div>}</td>
                <td>{n.estate} <DataBadge c={n.data_class} />{n.block && <div className="small muted">{n.block}</div>}</td>
                <td>{human(n.device_tier)}</td>
                <td><span className={`badge ${NODE_TONE[n.status]}`}><span className="dot" />{n.status}</span></td>
                <td className="small">{n.assigned_model_name ? <>{n.assigned_model_name}<div className="muted num" title={n.assigned_model_sha256 ?? ""}>{short(n.assigned_model_sha256)}</div></> : <span className="muted">none</span>}
                  {n.model_mismatch && <div><span className="badge bad">device reports a different model</span></div>}</td>
                <td className="small">{n.last_heartbeat_at ? <>{new Date(n.last_heartbeat_at).toLocaleString()}<div className="muted">by {n.reported_by}</div></> : <span className="muted">{n.heartbeat_label}</span>}</td>
                <td className="num small">{n.reported_latency_ms != null ? `${fmt(n.reported_latency_ms, 1)} ms` : "–"} · {n.reported_fps != null ? fmt(n.reported_fps, 1) : "–"}</td>
                <td className="num">{fmt(n.offline_queue_count)}</td>
                <td style={{ whiteSpace: "nowrap", textAlign: "right" }}>
                  {manager && <button className="btn sm" onClick={() => setModal({ kind: "assign", node: n })}>Assign</button>}{" "}
                  <button className="btn sm" onClick={() => setModal({ kind: "heartbeat", node: n })}>Heartbeat</button>{" "}
                  {n.assigned_feature && <button className="btn sm ghost" title="Manifest for this node" onClick={() =>
                    download(`/api/feature5/edge/manifest?feature=${n.assigned_feature}&node_id=${n.id}`, `agrinexa_${n.node_code}_manifest.json`).catch((e) => toast(e.message, true))}><Download size={14} /></button>}
                  {can("admin") && <button className="btn sm ghost" title="Delete node" onClick={() => del(n)}><Trash2 size={14} /></button>}
                </td>
              </tr>))}</tbody>
          </table></div>}
      </section>

      {modal?.kind === "register" && <RegisterModal o={o} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal?.kind === "assign" && pk.data && <AssignModal node={modal.node} pkgs={pk.data.packages} o={o} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal?.kind === "heartbeat" && <HeartbeatModal node={modal.node} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
    </div>
  );
}

function RegisterModal({ o, onClose, onDone }: { o: Overview; onClose(): void; onDone(): void }) {
  const { estates } = useEstate();
  const toast = useToast();
  const all = [...o.real, ...o.non_real];
  const [f, setF] = useState({ estate_id: all[0]?.id ?? 0, block_id: "", node_code: "", device_tier: "jetson_nano", notes: "" });
  const blocks = estates.find((e) => e.id === f.estate_id)?.blocks ?? [];
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api("/api/feature5/nodes", { method: "POST", json: { ...f, block_id: f.block_id ? Number(f.block_id) : null } });
      toast(`Node ${f.node_code} registered`); onDone();
    } catch (err: any) { toast(err.message, true); }
  };
  return (
    <Modal title="Register edge node" onClose={onClose}>
      <form className="grid" style={{ gap: 12 }} onSubmit={submit}>
        <div className="form-grid">
          <label className="field"><span>Estate</span><select className="input" value={f.estate_id} onChange={(e) => setF({ ...f, estate_id: Number(e.target.value), block_id: "" })}>
            {all.map((e) => <option key={e.id} value={e.id}>{e.name}{e.data_class !== "real" ? ` (${e.data_class})` : ""}</option>)}</select></label>
          <label className="field"><span>Block (optional)</span><select className="input" value={f.block_id} onChange={(e) => setF({ ...f, block_id: e.target.value })}>
            <option value="">Whole estate</option>{blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select></label>
          <label className="field"><span>Node code</span><input className="input" required maxLength={64} value={f.node_code} onChange={(e) => setF({ ...f, node_code: e.target.value })} placeholder="e.g. GW-B031-01" /></label>
          <label className="field"><span>Device tier</span><select className="input" value={f.device_tier} onChange={(e) => setF({ ...f, device_tier: e.target.value })}>
            {TIERS.map((t) => <option key={t} value={t}>{human(t)}</option>)}</select></label>
        </div>
        <label className="field"><span>Notes</span><input className="input" maxLength={1000} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
        <div className="actions"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!f.node_code.trim()}>Register</button></div>
      </form>
    </Modal>
  );
}

function AssignModal({ node, pkgs, o, onClose, onDone }: { node: Node; pkgs: Pkg[]; o: Overview; onClose(): void; onDone(): void }) {
  const toast = useToast();
  const est = [...o.real, ...o.non_real].find((e) => e.id === node.estate_id);
  const fitting = pkgs.filter((p) => p.available && (p.feature === "feature1" || p.kind === est?.yield_mode));
  const [key, setKey] = useState(fitting[0]?.key ?? "");
  const p = pkgs.find((x) => x.key === key);
  const tier = p?.tiers[node.device_tier];
  const submit = async (e: FormEvent) => {
    e.preventDefault(); if (!p?.file) return;
    try {
      await api(`/api/feature5/nodes/${node.id}/assign`, { method: "PATCH", json: { feature: p.feature, kind: p.kind ?? null, model_sha256: p.file.sha256 } });
      toast(`Model assigned to ${node.node_code}`); onDone();
    } catch (err: any) { toast(err.message, true); }
  };
  return (
    <Modal title={`Assign model · ${node.node_code}`} onClose={onClose}>
      <form className="grid" style={{ gap: 12 }} onSubmit={submit}>
        <label className="field"><span>Package</span><select className="input" value={key} onChange={(e) => setKey(e.target.value)}>
          {fitting.map((x) => <option key={x.key} value={x.key}>{x.feature === "feature1" ? "M1 detector" : `M2 ${x.kind} Ridge`} · {x.model_name}</option>)}</select>
          <small>Yield models are offered only when they match {node.estate}'s schema ({est ? MODE_LABEL[est.yield_mode].toLowerCase() : "unknown"}).</small></label>
        {p?.file && <div className="small" style={{ wordBreak: "break-all" }}><b>Checksum sent for verification:</b> {p.file.sha256}</div>}
        {tier && !tier.supported && <div className="notice amber"><AlertTriangle size={16} /><div>{human(node.device_tier)}: {tier.note}</div></div>}
        <div className="actions"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!p || !tier?.supported}>Assign</button></div>
      </form>
    </Modal>
  );
}

function HeartbeatModal({ node, onClose, onDone }: { node: Node; onClose(): void; onDone(): void }) {
  const toast = useToast();
  const [f, setF] = useState({ latency_ms: "", fps: "", offline_queue_count: String(node.offline_queue_count), model_sha256: node.assigned_model_sha256 ?? "" });
  const num = (v: string) => (v.trim() === "" ? null : Number(v));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api(`/api/feature5/nodes/${node.id}/heartbeat`, { method: "POST", json: { latency_ms: num(f.latency_ms), fps: num(f.fps),
        offline_queue_count: num(f.offline_queue_count), model_sha256: f.model_sha256.trim() || null } });
      toast("Heartbeat recorded"); onDone();
    } catch (err: any) { toast(err.message, true); }
  };
  return (
    <Modal title={`Record heartbeat · ${node.node_code}`} onClose={onClose}>
      <form className="grid" style={{ gap: 12 }} onSubmit={submit}>
        <div className="notice"><Info size={16} /><div>Enter only what the device reports (its own timing and queue). Leave a field empty if the device did not report it.</div></div>
        <div className="form-grid">
          <label className="field"><span>Latency (ms)</span><input className="input" type="number" min={0} step="any" value={f.latency_ms} onChange={(e) => setF({ ...f, latency_ms: e.target.value })} /></label>
          <label className="field"><span>FPS</span><input className="input" type="number" min={0} step="any" value={f.fps} onChange={(e) => setF({ ...f, fps: e.target.value })} /></label>
          <label className="field"><span>Offline queue (items)</span><input className="input" type="number" min={0} step={1} value={f.offline_queue_count} onChange={(e) => setF({ ...f, offline_queue_count: e.target.value })} /></label>
        </div>
        <label className="field"><span>Model SHA-256 running on the device</span><input className="input" maxLength={64} value={f.model_sha256} onChange={(e) => setF({ ...f, model_sha256: e.target.value })} /></label>
        <div className="actions"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn primary">Record heartbeat</button></div>
      </form>
    </Modal>
  );
}
