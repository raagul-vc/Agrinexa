import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertTriangle, BarChart3, CloudRain, Database, Download, FlaskConical, Info, Layers, Leaf, Save, Scale, Sprout, Tractor, Trash2,
} from "lucide-react";
import { api } from "../../api";
import { useAuth, useDeepLinkBlock, useEstate, useLoad, useToast } from "../../state";
import Solutions from "./Solutions";
import { Card, DataBadge, Empty, ErrorBox, Kpi, PageHead, Spinner, fmt, fmtDate } from "../../ui";

// ---------------------------------------------------------------- API types
type Mode = "monthly" | "annual" | "empty";
interface Bounds { min: number; p25: number; median: number; p75: number; max: number; n: number }
interface Preset { key: string; label: string; description: string; params: Partial<Params> }
interface ModelMeta { name: string; kind: string; metrics: Record<string, any>; interval: { coverage: number | null; basis: string } | null; caveats?: string[] }
interface Context {
  estate: { id: number; name: string; data_class: string };
  mode: Mode; unit: string; max_horizon: number;
  blocks: { block_id: number; code: string; area_ha: number | null; latest_period: string }[];
  bounds: Record<string, Bounds | null>;
  model: ModelMeta | null;
  presets: Preset[];
}
interface Params {
  horizon_months: number; rain_delta_pct: number; water_deficit_mm: number | null; fert_kg_per_palm: number | null;
  nbi_delta: number; leaf_refresh: boolean; harvest_recovery_pct: number;
}
interface Step {
  period: string; baseline_t_ha: number; baseline_low: number | null; baseline_high: number | null;
  model_t_ha: number; model_low: number | null; model_high: number | null; harvest_adjusted_t_ha: number;
}
interface SensRow { block_id: number; code: string; area_ha: number | null; baseline_t_ha: number; model_t_ha: number; harvest_adjusted_t_ha: number; model_delta_t_ha: number; delta_t_ha: number; delta_ffb_t: number | null }
interface SimResult {
  mode: Mode; unit: string; scope: "block" | "estate"; block: { id: number; code: string; area_ha: number | null } | null;
  horizon_months: number; periods: string[]; model: ModelMeta;
  kpis: {
    baseline_t_ha: number; model_t_ha: number; model_low_t_ha: number | null; model_high_t_ha: number | null;
    harvest_adjusted_t_ha: number; model_delta_t_ha: number; delta_t_ha: number; harvest_delta_t_ha: number;
    area_ha: number | null; baseline_ffb_t: number | null; harvest_adjusted_ffb_t: number | null; delta_ffb_t: number | null;
    blocks_simulated: number; blocks_skipped: number;
  };
  trajectory: Step[];
  attribution: { driver: string; label: string; t_ha: number; kg_ha: number; layer: "model" | "operational" }[];
  ood_warnings: { driver: string; message: string }[];
  estate_rollup: { top_sensitive: SensRow[]; blocks_without_area: string[]; skipped_blocks: string[] } | null;
  drivers: { modelled: string[]; sensitivity_bounded: string[]; not_modelled: string[] };
  honesty_notes: string[];
}
interface Scenario {
  id: number; estate_id: number; block_id: number | null; name: string; horizon_months: number;
  params: Params & Record<string, unknown>; created_by: number | null; created_at: string;
  summary: {
    mode: Mode; unit: string; scope: string; block_code: string | null; periods: string[];
    baseline_t_ha: number; model_t_ha: number; model_low_t_ha: number | null; model_high_t_ha: number | null;
    harvest_adjusted_t_ha: number; delta_t_ha: number; model_delta_t_ha: number; delta_ffb_t: number | null;
    blocks_simulated: number; ood_count: number; model_name: string;
  };
}

const DEFAULTS: Params = { horizon_months: 6, rain_delta_pct: 0, water_deficit_mm: null, fert_kg_per_palm: null, nbi_delta: 0, leaf_refresh: false, harvest_recovery_pct: 100 };
const signed = (v: number | null | undefined, d = 2) => (v == null ? "–" : `${v > 0 ? "+" : ""}${fmt(v, d)}`);
const tone = (v: number | null | undefined) => (v == null || Math.abs(v) < 1e-9 ? "" : v > 0 ? "var(--good)" : "var(--bad)");

// ---------------------------------------------------------------- page
export default function SimulatorDashboard() {
  const { estate, estateId, estates, setEstateId } = useEstate();
  const { user, can } = useAuth();
  const toast = useToast();
  const ctx = useLoad(() => (estateId ? api<Context>(`/api/feature3/context?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const scen = useLoad(() => (estateId ? api<Scenario[]>(`/api/feature3/scenarios?estate_id=${estateId}`) : Promise.resolve([])), [estateId]);
  const [blockId, setBlockId] = useState<number | "">("");
  const [params, setParams] = useState<Params>(DEFAULTS);
  const [preset, setPreset] = useState("normal");
  const [res, setRes] = useState<SimResult | null>(null);
  const [simErr, setSimErr] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [name, setName] = useState("");
  const [compare, setCompare] = useState<number[]>([]);
  const c = ctx.data;
  const annual = c?.mode === "annual";
  const [, setSp] = useSearchParams();
  const linkBlock = useDeepLinkBlock();

  // reset controls when the estate (and so the data mode) changes
  useEffect(() => {
    setBlockId(""); setRes(null); setSimErr(null); setCompare([]); setPreset("normal");
    setParams({ ...DEFAULTS, horizon_months: c?.max_horizon === 1 ? 1 : 6 });
  }, [c]);

  // deep link from Module 2 / Module 4 (`?block_id=`): pre-select that block once its estate context is loaded
  useEffect(() => {
    if (!linkBlock || !c || c.estate.id !== estateId) return;
    if (c.blocks.some((b) => b.block_id === linkBlock)) setBlockId(linkBlock);
    setSp({}, { replace: true });
  }, [linkBlock, c]); // eslint-disable-line react-hooks/exhaustive-deps

  // live re-simulation (debounced) whenever a control changes
  useEffect(() => {
    if (!c || c.mode === "empty" || !c.model || !estateId) return;
    let alive = true;
    const t = setTimeout(() => {
      setRunning(true);
      api<SimResult>("/api/feature3/simulate", { method: "POST", json: { estate_id: estateId, block_id: blockId === "" ? null : blockId, ...body(params, annual) } })
        .then((r) => { if (alive) { setRes(r); setSimErr(null); } })
        .catch((e) => alive && setSimErr(e.message))
        .finally(() => alive && setRunning(false));
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [c, estateId, blockId, params, annual]);

  const set = (patch: Partial<Params>) => { setParams((p) => ({ ...p, ...patch })); setPreset(""); };
  const applyPreset = (p: Preset) => {
    setParams({ ...DEFAULTS, horizon_months: params.horizon_months, ...p.params });
    setPreset(p.key);
  };

  async function save() {
    if (!estateId || !name.trim()) return;
    try {
      await api("/api/feature3/scenarios", { method: "POST", json: { estate_id: estateId, block_id: blockId === "" ? null : blockId, name: name.trim(), ...body(params, annual) } });
      toast(`Saved scenario "${name.trim()}"`); setName(""); scen.reload();
    } catch (e: any) { toast(e.message, true); }
  }
  async function remove(s: Scenario) {
    try {
      await api(`/api/feature3/scenarios/${s.id}`, { method: "DELETE" });
      setCompare((x) => x.filter((id) => id !== s.id)); scen.reload(); toast(`Deleted "${s.name}"`);
    } catch (e: any) { toast(e.message, true); }
  }
  const toggleCompare = (id: number) => setCompare((x) => (x.includes(id) ? x.filter((i) => i !== id) : x.length >= 4 ? x : [...x, id]));

  if (!estateId) return <Empty title="No estate selected" icon={<Database size={22} />}>Add an estate in settings to start simulating.</Empty>;
  if (ctx.error) return <ErrorBox msg={ctx.error} />;
  if (ctx.loading || !c) return <Spinner label="Loading simulator" />;

  const realEstates = estates.filter((e) => e.id !== estateId && e.data_class === "real");
  const head = (
    <PageHead
      eyebrow={<><FlaskConical size={14} />Module 3 · Solutions &amp; Impact Simulator</>}
      title={<span style={{ display: "inline-flex", alignItems: "center", gap: 10 }}>{estate?.name ?? c.estate.name} <DataBadge c={c.estate.data_class} /></span>}
      sub="What to do in each block (from Module 1 + 2 deficits), and what-if yield impact on the evaluated Module 2 models."
      actions={<span className={`badge ${c.mode === "empty" ? "outline" : "brand"}`}>{c.mode === "monthly" ? "Monthly block data" : c.mode === "annual" ? "Annual cohort data" : "No yield data"}</span>}
    />
  );

  if (c.mode === "empty" || !c.model) {
    return (
      <div className="grid" style={{ gap: 22 }}>
        {head}
        <Solutions estateId={estateId} focusBlock={linkBlock} />
        <Card>
          <Empty title={c.mode === "empty" ? "This estate has no yield history yet" : "No trained yield model on this server"} icon={<Database size={22} />}>
            {c.mode === "empty" ? "The simulator re-scores the Module 2 yield models, so it needs monthly block yields or annual cohort records." : "Module 2 model artifacts were not found."}
            <div className="actions" style={{ justifyContent: "center", marginTop: 12 }}>
              <Link to="/learning" className="btn primary sm">Import data in Self-Learning</Link>
              {realEstates.slice(0, 3).map((e) => <button key={e.id} className="btn sm" onClick={() => setEstateId(e.id)}>{e.name}</button>)}
            </div>
          </Empty>
        </Card>
      </div>
    );
  }

  const k = res?.kpis;
  const unitTotal = annual ? "t/Ha (next year)" : `t/Ha over ${res?.horizon_months ?? params.horizon_months} mo`;
  const harvestOn = params.harvest_recovery_pct !== 100;
  const wd = c.bounds.water_deficit_mm, fert = c.bounds.fert_kg_per_palm, rain = c.bounds.rain_mm_month, nbi = c.bounds.dris_nbi;
  const scenarios = scen.data ?? [];
  const compared = compare.map((id) => scenarios.find((s) => s.id === id)).filter((s): s is Scenario => !!s);

  return (
    <div className="grid" style={{ gap: 22 }}>
      {head}
      <Solutions estateId={estateId} focusBlock={linkBlock} />

      {/* -------- controls */}
      <Card title="Scenario" icon={<Layers size={16} />} right={running ? <span className="small muted">Simulating…</span> : null}>
        <div className="grid" style={{ gap: 16 }}>
          <div className="toolbar" style={{ marginBottom: 0 }}>
            <label className="field" style={{ minWidth: 220 }}>
              <span>Scope</span>
              <select className="select" value={blockId} onChange={(e) => setBlockId(e.target.value === "" ? "" : Number(e.target.value))} aria-label="Block">
                <option value="">All mature blocks ({c.blocks.length}), area-weighted</option>
                {c.blocks.map((b) => <option key={b.block_id} value={b.block_id}>{b.code}{b.area_ha ? ` · ${fmt(b.area_ha, 1)} ha` : ""} · last {b.latest_period}</option>)}
              </select>
            </label>
            <div className="field">
              <span>Quick presets</span>
              <div className="seg" role="group" aria-label="Presets" style={{ flexWrap: "wrap" }}>
                {c.presets.map((p) => <button key={p.key} className={preset === p.key ? "on" : ""} title={p.description} onClick={() => applyPreset(p)}>{p.label}</button>)}
              </div>
            </div>
          </div>
          <div className="form-grid">
            {annual ? <>
              <Slider icon={<CloudRain size={14} />} label="Water deficit (previous year)" unit="mm" value={params.water_deficit_mm ?? wd?.median ?? -200}
                min={-1000} max={0} step={5} bounds={wd} onChange={(v) => set({ water_deficit_mm: v })}
                hint={params.water_deficit_mm == null ? "Each block keeps its own recorded deficit until you move this." : "Applied to every simulated block."} />
              <Slider icon={<Sprout size={14} />} label="Fertiliser rate" unit="kg/palm" value={params.fert_kg_per_palm ?? fert?.median ?? 0}
                min={0} max={4} step={0.05} decimals={2} bounds={fert} onChange={(v) => set({ fert_kg_per_palm: v })}
                hint={params.fert_kg_per_palm == null ? "Each block keeps its own recorded rate until you move this." : "Applied to every simulated block."} />
            </> : <>
              <Slider icon={<CloudRain size={14} />} label="Rainfall change" unit="%" value={params.rain_delta_pct} min={-90} max={150} step={5} signedValue
                onChange={(v) => set({ rain_delta_pct: v })}
                hint={rain ? `Normal estate range: ${fmt(rain.min)}–${fmt(rain.max)} mm/mo.` : "No weather history for this estate."} />
              <Slider icon={<Leaf size={14} />} label="Leaf nutrition improvement" unit="DRIS" value={-params.nbi_delta} min={-100} max={100} step={1} signedValue
                onChange={(v) => set({ nbi_delta: -v, leaf_refresh: v !== 0 || params.leaf_refresh })}
                hint={nbi ? "Positive = better balanced (lowers DRIS imbalance)." : "No leaf samples: no effect."} />
              <Slider icon={<BarChart3 size={14} />} label="Horizon" unit="months" value={params.horizon_months} min={1} max={c.max_horizon} step={1}
                onChange={(v) => set({ horizon_months: v })} />
            </>}
            <Slider icon={<Tractor size={14} />} label="Harvest recovery (operational)" unit="%" value={params.harvest_recovery_pct} min={80} max={100} step={1}
              onChange={(v) => set({ harvest_recovery_pct: v })} hint="Bunches harvested on time (<100% = delayed rounds, separate from ML)." />
          </div>
          {!annual && params.nbi_delta !== 0 && (
            <label className="small" style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input type="checkbox" checked={params.leaf_refresh} onChange={(e) => set({ leaf_refresh: e.target.checked })} />
              Count as fresh leaf test after fertiliser action (resets sample age)
            </label>
          )}
        </div>
      </Card>

      {simErr && <div className="notice amber"><AlertTriangle size={17} /><div>{simErr}</div></div>}
      {res && res.ood_warnings.length > 0 && (
        <div className="notice amber" role="alert"><AlertTriangle size={17} />
          <div><b>Outside this estate's observed history</b>{res.ood_warnings.map((w) => <div key={w.driver}>{w.message}</div>)}</div>
        </div>
      )}
      {res?.model.caveats?.map((m) => <div key={m} className="notice amber"><AlertTriangle size={17} /><div><b>Model caveat. </b>{m}</div></div>)}

      {!res ? <Card><Spinner label="Simulating" /></Card> : <>
        {/* -------- KPIs */}
        <div className="grid g-4">
          <Kpi icon={<BarChart3 size={18} />} label="Baseline yield" value={`${fmt(k!.baseline_t_ha, 2)}`} hint={`${unitTotal} · no change`} />
          <Kpi icon={<FlaskConical size={18} />} tone="blue" label="ML model forecast" value={fmt(k!.model_t_ha, 2)}
            hint={<>{k!.model_low_t_ha != null ? `${fmt(k!.model_low_t_ha, 2)}–${fmt(k!.model_high_t_ha, 2)} · ` : ""}<span style={{ color: tone(k!.model_delta_t_ha) }}>{signed(k!.model_delta_t_ha)}</span> vs baseline</>} />
          <Kpi icon={<Tractor size={18} />} tone={harvestOn ? "amber" : ""} label="Net operational yield" value={fmt(k!.harvest_adjusted_t_ha, 2)}
            hint={<>with {fmt(params.harvest_recovery_pct)}% harvest recovery · <span style={{ color: tone(k!.delta_t_ha) }}>{signed(k!.delta_t_ha)}</span></>} />
          <Kpi icon={<Scale size={18} />} tone={(k!.delta_ffb_t ?? 0) < 0 ? "red" : ""} label={res.scope === "estate" ? "Estate FFB change" : "Block FFB change"}
            value={k!.delta_ffb_t != null ? <span style={{ color: tone(k!.delta_ffb_t) }}>{signed(k!.delta_ffb_t, 1)} t</span> : "–"}
            hint={k!.area_ha ? `${fmt(k!.area_ha, 1)} ha · ${k!.blocks_simulated} block${k!.blocks_simulated === 1 ? "" : "s"}` : "No block area recorded"} />
        </div>

        <div className="grid g-main">
          <Card title="Yield trajectory" sub={`${res.unit}${res.scope === "estate" ? " · area-weighted" : ` · ${res.block?.code}`}`} icon={<BarChart3 size={16} />}
            right={<Legend harvest={harvestOn} band={!!res.model.interval} />}>
            <TrajectoryChart rows={res.trajectory} harvest={harvestOn} />
          </Card>
          <Card title="What moved the yield" sub={`kg/Ha, ${annual ? "next year" : `${res.horizon_months}-month total`}`} icon={<Scale size={16} />}>
            <Attribution rows={res.attribution} />
          </Card>
        </div>

        {res.estate_rollup && (
          <Card title="Most sensitive blocks" sub="top 5 by net change" icon={<Layers size={16} />} pad={false}>
            <div className="table-wrap"><table className="t">
              <thead><tr><th>Block</th><th>Area</th><th>Baseline</th><th>Model</th><th>Net (harvest)</th><th>Δ t/Ha</th><th>Δ FFB</th></tr></thead>
              <tbody>{res.estate_rollup.top_sensitive.map((r) => (
                <tr key={r.block_id} className="click" onClick={() => setBlockId(r.block_id)} title="Simulate this block">
                  <td className="strong">{r.code}</td><td className="num">{r.area_ha ? `${fmt(r.area_ha, 1)} ha` : "–"}</td>
                  <td className="num">{fmt(r.baseline_t_ha, 2)}</td><td className="num">{fmt(r.model_t_ha, 2)}</td>
                  <td className="num">{fmt(r.harvest_adjusted_t_ha, 2)}</td>
                  <td className="num strong" style={{ color: tone(r.delta_t_ha) }}>{signed(r.delta_t_ha)}</td>
                  <td className="num" style={{ color: tone(r.delta_ffb_t) }}>{r.delta_ffb_t != null ? `${signed(r.delta_ffb_t, 1)} t` : "–"}</td>
                </tr>))}</tbody>
            </table></div>
            {(res.estate_rollup.skipped_blocks.length > 0 || res.estate_rollup.blocks_without_area.length > 0) && (
              <div className="small muted" style={{ padding: "10px 16px" }}>
                {res.estate_rollup.skipped_blocks.length > 0 && `${res.kpis.blocks_skipped} block(s) skipped for short history. `}
                {res.estate_rollup.blocks_without_area.length > 0 && `${res.estate_rollup.blocks_without_area.length} block(s) have no area, so they add no tonnes.`}
              </div>)}
          </Card>
        )}

        <Card title="How to read this" icon={<Info size={16} />}>
          <div className="grid g-3" style={{ gap: 14 }}>
            <DriverList title="Modelled by the ML forecast" items={res.drivers.modelled} />
            <DriverList title="Your assumptions (sensitivity)" items={res.drivers.sensitivity_bounded} />
            <DriverList title="Not modelled" items={res.drivers.not_modelled} />
          </div>
          <ul className="small muted" style={{ margin: "14px 0 0", paddingLeft: 18, display: "grid", gap: 4 }}>
            {res.honesty_notes.filter((n) => !res.model.caveats?.includes(n)).map((n) => <li key={n}>{n}</li>)}
          </ul>
        </Card>
      </>}

      {/* -------- saved scenarios */}
      <Card title="Saved scenarios" sub={`${scenarios.length} for this estate · tick up to 4 to compare`} icon={<Save size={16} />}
        right={<button className="btn sm" disabled={!scenarios.length} onClick={() => exportCsv(scenarios, c.estate.name)}><Download size={14} />Export CSV</button>}>
        <div className="grid" style={{ gap: 14 }}>
          {can("admin", "manager", "agronomist", "worker") && (
            <div className="toolbar" style={{ marginBottom: 0 }}>
              <input className="input" style={{ maxWidth: 320 }} placeholder="Name this scenario, e.g. Dry Q1 + late harvest" value={name} maxLength={120}
                onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && save()} aria-label="Scenario name" />
              <button className="btn primary" disabled={!name.trim() || !res} onClick={save}><Save size={15} />Save current scenario</button>
            </div>
          )}
          {scen.error ? <div className="small" style={{ color: "var(--bad)" }}>{scen.error}</div> : !scenarios.length ? (
            <div className="small muted">No saved scenarios yet. Each saved scenario is recomputed on the server from its settings.</div>
          ) : (
            <div className="table-wrap"><table className="t">
              <thead><tr><th>Compare</th><th>Name</th><th>Scope</th><th>Period</th><th>Model</th><th>Net</th><th>Δ t/Ha</th><th>Δ FFB</th><th>Out of range</th><th>Saved</th><th /></tr></thead>
              <tbody>{scenarios.map((s) => (
                <tr key={s.id}>
                  <td><input type="checkbox" aria-label={`Compare ${s.name}`} checked={compare.includes(s.id)} disabled={!compare.includes(s.id) && compare.length >= 4} onChange={() => toggleCompare(s.id)} /></td>
                  <td className="strong">{s.name}</td>
                  <td>{s.summary.block_code ?? "All blocks"}</td>
                  <td className="small">{s.summary.periods[0] === s.summary.periods[1] ? s.summary.periods[0] : `${s.summary.periods[0]} → ${s.summary.periods[1]}`}</td>
                  <td className="num">{fmt(s.summary.model_t_ha, 2)}</td>
                  <td className="num">{fmt(s.summary.harvest_adjusted_t_ha, 2)}</td>
                  <td className="num strong" style={{ color: tone(s.summary.delta_t_ha) }}>{signed(s.summary.delta_t_ha)}</td>
                  <td className="num" style={{ color: tone(s.summary.delta_ffb_t) }}>{s.summary.delta_ffb_t != null ? `${signed(s.summary.delta_ffb_t, 1)} t` : "–"}</td>
                  <td>{s.summary.ood_count ? <span className="badge warn">{s.summary.ood_count}</span> : <span className="muted small">–</span>}</td>
                  <td className="small muted">{fmtDate(s.created_at)}</td>
                  <td>{(s.created_by === user?.id || can("admin", "manager", "agronomist")) && (
                    <button className="btn ghost sm" aria-label={`Delete ${s.name}`} onClick={() => remove(s)}><Trash2 size={14} /></button>)}</td>
                </tr>))}</tbody>
            </table></div>
          )}
          {compared.length >= 2 && <CompareTable rows={compared} />}
        </div>
      </Card>
    </div>
  );
}

function body(p: Params, annual: boolean) {
  return annual
    ? { water_deficit_mm: p.water_deficit_mm, fert_kg_per_palm: p.fert_kg_per_palm, harvest_recovery_pct: p.harvest_recovery_pct }
    : { horizon_months: p.horizon_months, rain_delta_pct: p.rain_delta_pct, nbi_delta: p.nbi_delta, leaf_refresh: p.leaf_refresh, harvest_recovery_pct: p.harvest_recovery_pct };
}

// ---------------------------------------------------------------- controls
function Slider({ icon, label, unit, value, min, max, step, onChange, bounds, hint, decimals = 0, signedValue }: {
  icon: ReactNode; label: string; unit: string; value: number; min: number; max: number; step: number;
  onChange(v: number): void; bounds?: Bounds | null; hint?: string; decimals?: number; signedValue?: boolean;
}) {
  const out = bounds != null && (value < bounds.min - 1e-9 || value > bounds.max + 1e-9);
  const pos = (v: number) => `${((Math.min(max, Math.max(min, v)) - min) / (max - min)) * 100}%`;
  return (
    <label className="field">
      <span style={{ display: "flex", alignItems: "center", gap: 6 }}>{icon}{label}
        <b className="num" style={{ marginLeft: "auto", color: out ? "var(--warn)" : "var(--ink)" }}>{signedValue ? signed(value, decimals) : fmt(value, decimals)}{unit ? ` ${unit}` : ""}</b></span>
      <div style={{ position: "relative" }}>
        {bounds && <div aria-hidden="true" title="Observed range on this estate"
          style={{ position: "absolute", top: 4, height: 6, left: pos(bounds.min), width: `calc(${pos(bounds.max)} - ${pos(bounds.min)})`, background: "var(--brand-soft-2)", borderRadius: 3 }} />}
        <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))}
          style={{ width: "100%", accentColor: out ? "var(--warn)" : "var(--brand)", position: "relative" }} aria-label={label} />
      </div>
      <small>{bounds ? `Observed ${fmt(bounds.min, decimals || 1)} to ${fmt(bounds.max, decimals || 1)}${unit ? ` ${unit}` : ""} (shaded).${out ? " Outside history." : ""}` : hint}
        {bounds && hint ? ` ${hint}` : ""}</small>
    </label>
  );
}

function DriverList({ title, items }: { title: string; items: string[] }) {
  return <div><div className="small strong" style={{ marginBottom: 6 }}>{title}</div>
    <ul className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 4 }}>{items.map((i) => <li key={i}>{i}</li>)}</ul></div>;
}

// ---------------------------------------------------------------- charts (inline SVG)
function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(640);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(260, e.contentRect.width)));
    ro.observe(ref.current); return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

function Legend({ harvest, band }: { harvest: boolean; band: boolean }) {
  const item = (svg: ReactNode, t: string) => <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}><svg width="22" height="10">{svg}</svg>{t}</span>;
  return (
    <div className="small muted" style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
      {item(<line x1="0" y1="5" x2="22" y2="5" stroke="var(--ink-3)" strokeWidth="2" strokeDasharray="4 3" />, "Baseline")}
      {item(<line x1="0" y1="5" x2="22" y2="5" stroke="var(--series-1)" strokeWidth="2.5" />, "Scenario (model)")}
      {band && item(<rect x="0" y="1" width="22" height="8" fill="var(--series-1)" opacity=".15" />, "Uncertainty band")}
      {harvest && item(<line x1="0" y1="5" x2="22" y2="5" stroke="var(--accent)" strokeWidth="2" strokeDasharray="1 3" strokeLinecap="round" />, "Net of harvest")}
    </div>
  );
}

function TrajectoryChart({ rows, harvest }: { rows: Step[]; harvest: boolean }) {
  const [ref, w] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const h = 260, pl = 46, pr = 14, pt = 14, pb = 30;
  const vals = rows.flatMap((r) => [r.baseline_t_ha, r.model_t_ha, r.model_low ?? r.model_t_ha, r.model_high ?? r.model_t_ha, r.baseline_low ?? r.baseline_t_ha, r.harvest_adjusted_t_ha]);
  const lo = Math.max(0, Math.min(...vals)), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.12 || hi * 0.1 || 1;
  const min = Math.max(0, lo - pad), max = hi + pad;
  const n = rows.length;
  const iw = w - pl - pr;
  const x = (i: number) => (n === 1 ? pl + iw / 2 : pl + (i * iw) / (n - 1));
  const y = (v: number) => pt + (1 - (v - min) / (max - min)) * (h - pt - pb);
  const ticks = Array.from({ length: 5 }, (_, i) => min + ((max - min) * i) / 4);
  const line = (key: keyof Step) => rows.map((r, i) => `${i ? "L" : "M"}${x(i)},${y(r[key] as number)}`).join("");
  const hasBand = rows.every((r) => r.model_low != null && r.model_high != null);
  const band = hasBand && n > 1
    ? `M${rows.map((r, i) => `${x(i)},${y(r.model_high!)}`).join("L")}L${rows.map((_, j) => { const i = n - 1 - j; return `${x(i)},${y(rows[i].model_low!)}`; }).join("L")}Z` : "";
  const step = n > 1 ? iw / (n - 1) : iw;
  const tip = hover != null ? rows[hover] : null;
  return (
    <div className="chart" ref={ref} onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${w} ${h}`} height={h} role="img" aria-label="Baseline versus scenario yield trajectory">
        <g className="axis">{ticks.map((t) => <g key={t}><line className="gridline" x1={pl} x2={w - pr} y1={y(t)} y2={y(t)} />
          <text x={pl - 8} y={y(t) + 4} textAnchor="end">{fmt(t, 2)}</text></g>)}</g>
        {band && <path d={band} fill="var(--series-1)" opacity=".13" />}
        {hasBand && n === 1 && <rect x={x(0) - 22} y={y(rows[0].model_high!)} width={44} height={Math.max(1, y(rows[0].model_low!) - y(rows[0].model_high!))} rx={6} fill="var(--series-1)" opacity=".13" />}
        {n > 1 ? <>
          <path d={line("baseline_t_ha")} fill="none" stroke="var(--ink-3)" strokeWidth={2} strokeDasharray="5 4" />
          {harvest && <path d={line("harvest_adjusted_t_ha")} fill="none" stroke="var(--accent)" strokeWidth={2} strokeDasharray="1 4" strokeLinecap="round" />}
          <path d={line("model_t_ha")} fill="none" stroke="var(--series-1)" strokeWidth={2.5} />
        </> : <>
          <line x1={x(0) - 30} x2={x(0) + 30} y1={y(rows[0].baseline_t_ha)} y2={y(rows[0].baseline_t_ha)} stroke="var(--ink-3)" strokeWidth={2} strokeDasharray="5 4" />
          {harvest && <line x1={x(0) - 30} x2={x(0) + 30} y1={y(rows[0].harvest_adjusted_t_ha)} y2={y(rows[0].harvest_adjusted_t_ha)} stroke="var(--accent)" strokeWidth={2} strokeDasharray="1 4" strokeLinecap="round" />}
          <line x1={x(0) - 30} x2={x(0) + 30} y1={y(rows[0].model_t_ha)} y2={y(rows[0].model_t_ha)} stroke="var(--series-1)" strokeWidth={2.5} />
        </>}
        {rows.map((r, i) => <g key={r.period}>
          <circle cx={x(i)} cy={y(r.model_t_ha)} r={hover === i ? 5 : 3.5} fill="var(--series-1)" stroke="#fff" strokeWidth={1.5} />
          <text className="axis" x={x(i)} y={h - 8} textAnchor="middle" fill="var(--ink-3)" fontSize={11}>{r.period}</text>
          <rect className="hit" x={x(i) - step / 2} y={pt} width={Math.max(step, 24)} height={h - pt - pb} onMouseEnter={() => setHover(i)} />
        </g>)}
      </svg>
      {tip && hover != null && (
        <div className="tip" style={{ left: x(hover), top: y(tip.model_t_ha) }}>
          <b>{tip.period}</b>
          <div>Scenario {fmt(tip.model_t_ha, 3)}{tip.model_low != null ? ` (${fmt(tip.model_low, 2)}–${fmt(tip.model_high, 2)})` : ""}</div>
          <div>Baseline {fmt(tip.baseline_t_ha, 3)}</div>
          {harvest && <div>Net of harvest {fmt(tip.harvest_adjusted_t_ha, 3)}</div>}
        </div>
      )}
    </div>
  );
}

function Attribution({ rows }: { rows: SimResult["attribution"] }) {
  const shown = rows.filter((r) => r.driver !== "other" || Math.abs(r.kg_ha) >= 0.05);
  const maxAbs = Math.max(1, ...shown.map((r) => Math.abs(r.kg_ha)));
  const total = rows.reduce((a, r) => a + r.kg_ha, 0);
  return (
    <div style={{ display: "grid", gap: 12 }}>
      {shown.map((r) => {
        const wPct = (Math.abs(r.kg_ha) / maxAbs) * 50;
        return (
          <div key={r.driver} style={{ display: "grid", gap: 4 }}>
            <div className="small" style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
              <span>{r.label}{r.layer === "operational" && <span className="badge warn" style={{ marginLeft: 6 }}>operational</span>}</span>
              <b className="num" style={{ color: tone(r.kg_ha) }}>{signed(r.kg_ha, 1)}</b>
            </div>
            <div style={{ position: "relative", height: 10, background: "var(--surface-3)", borderRadius: 5 }}>
              <div style={{ position: "absolute", left: "50%", top: -2, bottom: -2, width: 1, background: "var(--line-2)" }} />
              {Math.abs(r.kg_ha) > 0 && <div style={{
                position: "absolute", top: 0, bottom: 0, borderRadius: 5, width: `${wPct}%`,
                left: r.kg_ha < 0 ? `${50 - wPct}%` : "50%", background: r.kg_ha < 0 ? "var(--bad)" : "var(--good)",
                opacity: r.layer === "operational" ? 0.55 : 0.85,
              }} />}
            </div>
          </div>
        );
      })}
      <div className="small" style={{ display: "flex", justifyContent: "space-between", borderTop: "1px solid var(--line)", paddingTop: 10 }}>
        <span className="strong">Net change vs baseline</span><b className="num" style={{ color: tone(total) }}>{signed(total, 1)} kg/Ha</b>
      </div>
      <div className="small muted">Ridge driver attribution: weight × change in standardised input, summed over the horizon.</div>
    </div>
  );
}

function CompareTable({ rows }: { rows: Scenario[] }) {
  const metric = (label: string, f: (s: Scenario) => ReactNode) => <tr key={label}><td className="muted">{label}</td>{rows.map((s) => <td key={s.id} className="num">{f(s)}</td>)}</tr>;
  const p = (s: Scenario) => s.params;
  return (
    <div>
      <div className="small strong" style={{ margin: "4px 0 8px" }}>Side-by-side comparison</div>
      <div className="table-wrap"><table className="t">
        <thead><tr><th /> {rows.map((s) => <th key={s.id}>{s.name}</th>)}</tr></thead>
        <tbody>
          {metric("Scope", (s) => s.summary.block_code ?? "All blocks")}
          {metric("Data mode", (s) => (s.summary.mode === "annual" ? "Annual cohort" : `Monthly · ${s.horizon_months} mo`))}
          {metric("Rainfall / water deficit", (s) => (s.summary.mode === "annual" ? (p(s).water_deficit_mm != null ? `${fmt(p(s).water_deficit_mm, 0)} mm` : "recorded") : `${signed(p(s).rain_delta_pct, 0)}%`))}
          {metric("Fertiliser / NBI", (s) => (s.summary.mode === "annual" ? (p(s).fert_kg_per_palm != null ? `${fmt(p(s).fert_kg_per_palm, 2)} kg/palm` : "recorded") : `NBI ${signed(p(s).nbi_delta, 0)}`))}
          {metric("Harvest recovery", (s) => `${fmt(p(s).harvest_recovery_pct)}%`)}
          {metric("Baseline", (s) => fmt(s.summary.baseline_t_ha, 2))}
          {metric("Model forecast", (s) => <>{fmt(s.summary.model_t_ha, 2)}{s.summary.model_low_t_ha != null && <div className="small muted">{fmt(s.summary.model_low_t_ha, 2)}–{fmt(s.summary.model_high_t_ha, 2)}</div>}</>)}
          {metric("Net of harvest", (s) => fmt(s.summary.harvest_adjusted_t_ha, 2))}
          {metric("Δ t/Ha", (s) => <b style={{ color: tone(s.summary.delta_t_ha) }}>{signed(s.summary.delta_t_ha)}</b>)}
          {metric("Δ FFB", (s) => (s.summary.delta_ffb_t != null ? <span style={{ color: tone(s.summary.delta_ffb_t) }}>{signed(s.summary.delta_ffb_t, 1)} t</span> : "–"))}
          {metric("Out-of-range drivers", (s) => (s.summary.ood_count ? <span className="badge warn">{s.summary.ood_count}</span> : "0"))}
        </tbody>
      </table></div>
    </div>
  );
}

function exportCsv(rows: Scenario[], estateName: string) {
  const cols = ["name", "scope", "mode", "period_from", "period_to", "horizon_months", "rain_delta_pct", "water_deficit_mm", "fert_kg_per_palm",
    "nbi_delta", "harvest_recovery_pct", "baseline_t_ha", "model_t_ha", "model_low_t_ha", "model_high_t_ha", "harvest_adjusted_t_ha",
    "delta_t_ha", "delta_ffb_t", "ood_count", "model_name", "saved_at"];
  const esc = (v: unknown) => { const s = v == null ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const lines = rows.map((s) => [s.name, s.summary.block_code ?? "All blocks", s.summary.mode, s.summary.periods[0], s.summary.periods[1], s.horizon_months,
    s.params.rain_delta_pct, s.params.water_deficit_mm, s.params.fert_kg_per_palm, s.params.nbi_delta, s.params.harvest_recovery_pct,
    s.summary.baseline_t_ha, s.summary.model_t_ha, s.summary.model_low_t_ha, s.summary.model_high_t_ha, s.summary.harvest_adjusted_t_ha,
    s.summary.delta_t_ha, s.summary.delta_ffb_t, s.summary.ood_count, s.summary.model_name, s.created_at].map(esc).join(","));
  const blob = new Blob([[cols.join(","), ...lines].join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `scenarios_${estateName.replace(/[^a-z0-9]+/gi, "_").toLowerCase()}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

