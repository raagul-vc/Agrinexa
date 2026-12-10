import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  Brain, ChevronDown, ChevronRight, ClipboardList, CloudRain, Database, Download, Images, Layers, Leaf, Lightbulb, Plus, ScanSearch, Search, Sprout, TrendingUp, Upload,
} from "lucide-react";
import { api, download, type Role } from "../../api";
import { AreaChart } from "../../charts";
import { useAuth, useDeepLinkBlock, useEstate, useLoad, useToast } from "../../state";
import { Card, DataBadge, Empty, ErrorBox, Kpi, Modal, PageHead, Spinner, fmt, fmtDate, human } from "../../ui";

interface Leaf {
  sampling_year: number; sampled_on: string; n_pct: number; p_pct: number; k_pct: number;
  ca_pct: number; mg_pct: number; b_ppm: number | null; dris_nbi: number;
  most_limiting: string; indices: Record<string, number>; statuses: Record<string, string>;
}
interface BlockRow {
  block_id: number; code: string; planting_year: number | null; plant_age_years: number | null;
  area_ha: number | null; yield_months: number;
  latest_year_month: string | null; latest_yield_t_ha: number | null; avg_12m_t_ha: number | null;
  forecast_target: string | null; forecast_next_t_ha: number | null; forecast_note: string | null;
  leaf: Leaf | null;
  soil_latest?: { sampling_year: number; ph_h2o: number | null; p_avail_ppm: number | null; cec: number | null } | null;
  treatments_count: number;
  signal_status: "attention" | "balanced" | "no_data"; // used only to hide blocks without any evidence
}
interface F2Overview {
  estate: { id: number; name: string; data_class: string };
  yield_mode?: "monthly" | "annual";
  yield_unit?: string;
  kpis: { blocks_total: number; yield_records: number; avg_12m_yield_t_ha: number | null; leaf_samples: number; soil_samples: number; treatments_logged: number; feedback_total: number; feedback_verified: number };
  monthly_series: { ym: string; mean_t_ha: number; blocks_reporting: number; rain_mm: number | null }[];
  blocks: BlockRow[];
  recent_treatments: { id: number; block: string; block_id: number; applied_on: string; category: string; product_name: string; nutrient_focus: string; dose_kg_per_palm: number | null; notes: string }[];
  recent_feedback: { id: number; block: string; block_id: number; observed_on: string; issue_category: string; action_taken: string; outcome_status: string; verified_yield_t_ha: number | null; notes: string }[];
}

type TabKey = "overview" | "actions";
type Entry = "harvest" | "leaf" | "soil" | "treatment" | "feedback" | "csv";
const ENTRIES: { k: Entry; label: string; roles: Role[] }[] = [
  { k: "harvest", label: "Monthly Harvest", roles: ["admin", "manager", "agronomist", "worker"] },
  { k: "leaf", label: "Leaf Nutrient Test", roles: ["admin", "agronomist"] },
  { k: "soil", label: "Soil Sample", roles: ["admin", "manager", "agronomist"] },
  { k: "treatment", label: "Applied Treatment", roles: ["admin", "manager", "agronomist", "worker"] },
  { k: "feedback", label: "Field Outcome Feedback", roles: ["admin", "manager", "agronomist", "worker"] },
  { k: "csv", label: "Upload CSV", roles: ["admin", "manager", "agronomist"] },
];
const NUTRIENTS: [key: string, name: string, field: keyof Leaf, unit: string, d: number][] = [
  ["N", "Nitrogen (N)", "n_pct", "%", 2], ["P", "Phosphorus (P)", "p_pct", "%", 3], ["K", "Potassium (K)", "k_pct", "%", 2],
  ["Ca", "Calcium (Ca)", "ca_pct", "%", 2], ["Mg", "Magnesium (Mg)", "mg_pct", "%", 2], ["B", "Boron (B)", "b_ppm", "ppm", 1],
];
const NUT_BADGE: Record<string, [string, string]> = { optimal: ["good", "OK"], low: ["warn", "Low"], high: ["yellow", "High"] };
const OUTCOME_TONE: Record<string, string> = { improved: "good", pending: "info", no_change: "warn", declined: "bad" };
const natural = (a: BlockRow, b: BlockRow) => a.code.localeCompare(b.code, undefined, { numeric: true });
const leafLow = (l: Leaf) => ["N", "P", "K", "Mg", "B"].some((k) => l.statuses[k] === "low");
const rainStatus = (mm: number | null) => (mm == null ? null : mm < 100 ? ["warn", "Dry (< 100 mm)"] : mm > 350 ? ["info", "Heavy wet (> 350 mm)"] : ["good", "Normal"]);

export default function LearningDashboard() {
  const { estates, estate, estateId, setEstateId } = useEstate();
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const linkBlock = useDeepLinkBlock();
  const [tab, setTab] = useState<TabKey>(() => (["treatments", "actions"].includes(sp.get("tab") ?? "") ? "actions" : "overview"));
  const [entry, setEntry] = useState<{ k: Entry; block?: number } | null>(null);
  const [detailBlockId, setDetailBlockId] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const [showEmpty, setShowEmpty] = useState(false);

  const { data, error, loading, reload } = useLoad(
    () => (estateId ? api<F2Overview>(`/api/feature2/overview?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const { data: blockDet } = useLoad(
    () => (detailBlockId ? api<any>(`/api/feature2/blocks/${detailBlockId}`) : Promise.resolve(null)), [detailBlockId]);

  const allowed = ENTRIES.filter((e) => can(...e.roles));
  const sorted = useMemo(() => [...(data?.blocks ?? [])].sort(natural), [data]);
  const emptyBlocks = sorted.filter((b) => b.signal_status === "no_data").length;
  const needle = q.trim().toLowerCase();
  const visible = sorted.filter((b) => (needle ? b.code.toLowerCase().includes(needle) : showEmpty || b.signal_status !== "no_data"));

  // Deep links: ?block_id=<id> opens the block; ?tab=treatments&block_id=<id> opens "Applied Treatment" for it.
  useEffect(() => {
    if (!linkBlock || !data || data.estate.id !== estateId) return;
    if (sp.get("tab") === "treatments") {
      setTab("actions");
      if (can("admin", "manager", "agronomist", "worker")) setEntry({ k: "treatment", block: linkBlock });
      else setDetailBlockId(linkBlock);
    } else setDetailBlockId(linkBlock);
    setSp({}, { replace: true });
  }, [linkBlock, data]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <ErrorBox msg={error} />;

  const unit = data?.yield_unit ?? "t/Ha";
  const rainRows = (data?.monthly_series ?? []).filter((m) => m.rain_mm != null);
  const lastRain = rainRows[rainRows.length - 1] ?? null;
  const rain3 = rainRows.slice(-3);
  const rainMean = rain3.length ? rain3.reduce((s, m) => s + (m.rain_mm ?? 0), 0) / rain3.length : null;
  const rs = rainStatus(lastRain?.rain_mm ?? null);
  const withLeaf = sorted.filter((b) => b.leaf);
  const lowLeaf = withLeaf.filter((b) => leafLow(b.leaf!)).length;
  const withSoil = sorted.filter((b) => b.soil_latest);
  const acidic = withSoil.filter((b) => (b.soil_latest?.ph_h2o ?? 99) < 4.5).length;

  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead
        eyebrow={<><Brain size={14} />Module 2</>}
        title="Field Conditions & Nutrition"
        sub={<>{estate?.name ?? "Select an estate"} {estate && <DataBadge c={estate.data_class} />} · Rainfall, soil health, leaf nutrients, and monthly harvest by block</>}
        actions={
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {estateId && <button className="btn sm" onClick={() => download(`/api/feature2/export.csv?estate_id=${estateId}`, `agrinexa_field_overview_estate_${estateId}.csv`)}
              title="One short row per block: harvest, leaf nutrients, soil, flowers and risk" data-testid="export-overview">
              <Download size={14} />Export all blocks (CSV)</button>}
            {allowed.length > 0 && (estate?.blocks.length ?? 0) > 0 && (
              <button className="btn primary sm" onClick={() => setEntry({ k: allowed[0].k })} data-testid="update-field-data"><Plus size={14} />Update field data</button>)}
          </div>
        }
      />

      <div className="seg" role="tablist" style={{ alignSelf: "start" }}>
        <button className={tab === "overview" ? "on" : ""} onClick={() => setTab("overview")} role="tab" aria-selected={tab === "overview"}>Field Overview</button>
        <button className={tab === "actions" ? "on" : ""} onClick={() => setTab("actions")} role="tab" aria-selected={tab === "actions"}>Treatments &amp; Actions Log</button>
      </div>

      {!data || loading ? <Spinner /> : (<>
        {data.kpis.yield_records === 0 && (
          <Card title="No harvest records for this estate yet" icon={<Database size={16} />}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
              <p className="muted small" style={{ margin: 0, maxWidth: 620 }}>Add monthly harvest (or upload a CSV) with “Update field data”, or open an estate that already has records.</p>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {estates.filter((e) => e.data_class === "real" && e.id !== estateId).map((e) => (
                  <button key={e.id} className="btn primary sm" onClick={() => setEstateId(e.id)}><Database size={14} />Open {e.name}</button>))}
              </div>
            </div>
          </Card>
        )}

        {tab === "overview" && (<>
          <div className="grid g-4">
            <Kpi icon={<CloudRain size={20} />} label="Rainfall & moisture" tone="blue"
              value={lastRain ? `${fmt(lastRain.rain_mm, 0)} mm` : "–"}
              hint={lastRain ? <>{lastRain.ym}{rainMean != null && ` · 3-month mean ${fmt(rainMean, 0)} mm/month`}{rs && <> · <span className={`badge ${rs[0]}`}>{rs[1]}</span></>}</> : "No rainfall recorded"} />
            <Kpi icon={<Leaf size={20} />} label="Leaf nutrition (N, P, K, Mg, B)"
              value={withLeaf.length ? `${withLeaf.length - lowLeaf} healthy · ${lowLeaf} low` : "No tests"}
              hint={`${withLeaf.length} of ${data.kpis.blocks_total} blocks tested`} tone={lowLeaf ? "amber" : ""} />
            <Kpi icon={<Layers size={20} />} label="Soil health"
              value={`${withSoil.length} / ${data.kpis.blocks_total} blocks`}
              hint={withSoil.length ? `${acidic} acidic (pH < 4.5) · ${data.kpis.soil_samples} soil samples` : "No soil samples yet"} />
            <Kpi icon={<TrendingUp size={20} />} label="Monthly harvest"
              value={data.kpis.avg_12m_yield_t_ha != null ? `${fmt(data.kpis.avg_12m_yield_t_ha, 2)} ${unit}` : "–"}
              hint={`12-month estate average · ${data.kpis.blocks_total} blocks`} />
          </div>

          <Card title="Monthly Estate Harvest & Rainfall" sub={`average harvest per block (${unit}); hover a month to see its rainfall`} icon={<TrendingUp size={16} />}>
            {data.monthly_series.length ? (
              <AreaChart label="Average harvest" unit={` ${unit}`} height={200}
                data={data.monthly_series.map((m) => ({ label: m.ym.length > 4 ? m.ym.slice(2) : m.ym, value: m.mean_t_ha,
                  sub: `${m.rain_mm != null ? `${fmt(m.rain_mm, 0)} mm rain · ` : ""}${m.blocks_reporting} blocks` }))} />
            ) : <Empty title="No harvest records yet" />}
          </Card>

          <div className="card card-pad" style={{ display: "grid", gap: 12 }} data-testid="m2-blocks">
            <div className="sol-bar">
              <label className="sol-search"><Search size={15} />
                <input className="input" placeholder="Search Block ID (e.g. B001)" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search block" data-testid="m2-search" /></label>
              {emptyBlocks > 0 && <button className={`btn sm ${showEmpty ? "primary" : ""}`} onClick={() => setShowEmpty((v) => !v)}>
                {showEmpty ? "Hide" : "Show"} {emptyBlocks} without records</button>}
              <span className="small muted" style={{ marginLeft: "auto" }}>{visible.length} of {sorted.length} blocks</span>
            </div>
            {!visible.length ? <Empty title={!sorted.length ? "No blocks in this estate" : needle ? "No blocks match your search" : `None of the ${sorted.length} blocks has records yet`} /> : (
              <div className="m2-grid" data-testid="m2-grid">
                {visible.map((b) => (
                  <button key={b.block_id} type="button" className="m2-tile" onClick={() => setDetailBlockId(b.block_id)} data-testid="m2-block">
                    <div className="top"><b>Block {b.code}</b>{b.plant_age_years != null && <span>{b.plant_age_years}y</span>}</div>
                    <div className="row"><span>Latest harvest</span><b>{b.latest_yield_t_ha != null ? `${fmt(b.latest_yield_t_ha, 2)} ${unit}` : "–"}</b></div>
                    <div className="row"><span>Leaf test</span><b>{b.leaf ? b.leaf.sampling_year : <span className="muted">No lab</span>}</b></div>
                    <em>Open details <ChevronRight size={12} style={{ verticalAlign: -2 }} /></em>
                  </button>))}
              </div>)}
          </div>
        </>)}

        {tab === "actions" && (
          <div className="grid g-2" style={{ gap: 20 }}>
            <Card title="Applied treatments" sub={`${data.recent_treatments.length} recent · fertiliser, lime, pruning and other field work`} icon={<Sprout size={16} />}
              right={can("admin", "manager", "agronomist", "worker") && <button className="btn sm" onClick={() => setEntry({ k: "treatment" })}><Plus size={14} />Add</button>} pad={false}>
              {!data.recent_treatments.length ? <Empty title="No treatments recorded yet" /> : (
                <div className="table-wrap"><table className="t">
                  <thead><tr><th>Date</th><th>Block</th><th>What was applied</th><th>For</th><th>Dose</th></tr></thead>
                  <tbody>{data.recent_treatments.map((tr) => (
                    <tr key={tr.id}>
                      <td className="small">{fmtDate(tr.applied_on)}</td><td className="strong">{tr.block}</td>
                      <td><b>{tr.product_name}</b><div className="small muted">{human(tr.category)}</div></td>
                      <td>{tr.nutrient_focus ? <span className="badge info">{tr.nutrient_focus}</span> : "–"}</td>
                      <td className="num">{tr.dose_kg_per_palm != null ? `${tr.dose_kg_per_palm} kg/palm` : "–"}</td>
                    </tr>))}</tbody>
                </table></div>)}
            </Card>
            <Card title="Field outcomes" sub={`${data.kpis.feedback_verified} checked in the field`} icon={<ClipboardList size={16} />}
              right={can("admin", "manager", "agronomist", "worker") && <button className="btn sm" onClick={() => setEntry({ k: "feedback" })}><Plus size={14} />Add</button>} pad={false}>
              {!data.recent_feedback.length ? <Empty title="No field outcomes recorded yet" /> : (
                <div className="table-wrap"><table className="t">
                  <thead><tr><th>Date</th><th>Block</th><th>Problem</th><th>Result</th><th>Harvest after</th><th></th></tr></thead>
                  <tbody>{data.recent_feedback.map((fb) => (
                    <tr key={fb.id}>
                      <td className="small">{fmtDate(fb.observed_on)}</td><td className="strong">{fb.block}</td>
                      <td>{human(fb.issue_category)}{fb.action_taken && <div className="small muted">{fb.action_taken}</div>}</td>
                      <td><span className={`badge ${OUTCOME_TONE[fb.outcome_status] ?? ""}`}>{human(fb.outcome_status)}</span></td>
                      <td className="num">{fb.verified_yield_t_ha != null ? `${fmt(fb.verified_yield_t_ha, 2)} t/Ha` : "–"}</td>
                      <td>{fb.outcome_status === "pending" && can("admin", "manager", "agronomist", "worker") && <VerifyButton fb={fb} onDone={reload} />}</td>
                    </tr>))}</tbody>
                </table></div>)}
            </Card>
          </div>
        )}
      </>)}

      {detailBlockId && (
        <BlockDetail row={data?.blocks.find((x) => x.block_id === detailBlockId) ?? null} det={blockDet} unit={unit} estateId={estateId}
          canLeaf={can("admin", "agronomist")}
          onLeaf={(id) => { setDetailBlockId(null); setEntry({ k: "leaf", block: id }); }}
          onClose={() => setDetailBlockId(null)} />
      )}
      {entry && estateId && (
        <UpdateFieldData estateId={estateId} blocks={estate?.blocks ?? []} allowed={allowed} start={entry.k} block={entry.block}
          onClose={() => setEntry(null)} onSaved={reload} />
      )}
    </div>
  );
}

// ---------------------------------------------------------------- one "Update field data" modal
function UpdateFieldData({ estateId, blocks, allowed, start, block, onClose, onSaved }: {
  estateId: number; blocks: { id: number; code: string }[]; allowed: typeof ENTRIES; start: Entry; block?: number; onClose(): void; onSaved(): void;
}) {
  const toast = useToast();
  const { reload: reloadEstates } = useEstate();
  const today = new Date().toISOString().slice(0, 10);
  const [k, setK] = useState<Entry>(allowed.some((e) => e.k === start) ? start : allowed[0]?.k ?? "harvest");
  const [blockId, setBlockId] = useState<number>(block ?? blocks[0]?.id ?? 0);
  const [f, setF] = useState<Record<string, string>>({});
  const [csvKind, setCsvKind] = useState<"yields" | "leaf_samples" | "treatments">("yields");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const v = (name: string, dflt = "") => f[name] ?? dflt;
  const set = (name: string) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [name]: e.target.value }));
  const num = (name: string) => (v(name) === "" ? null : Number(v(name)));
  const switchTo = (next: Entry) => { setK(next); setF({}); };

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true);
    try {
      if (k === "harvest") {
        await api("/api/feature2/yields", { method: "POST", json: { block_id: blockId, year: Number(v("year", today.slice(0, 4))), month: Number(v("month", String(Number(today.slice(5, 7))))), yield_t_ha: num("yield_t_ha") } });
        toast("Monthly harvest saved");
      } else if (k === "leaf") {
        await api("/api/feature2/leaf-samples", { method: "POST", json: { block_id: blockId, sampled_on: v("sampled_on", today),
          n_pct: num("n_pct"), p_pct: num("p_pct"), k_pct: num("k_pct"), ca_pct: num("ca_pct"), mg_pct: num("mg_pct"), b_ppm: num("b_ppm") } });
        toast("Leaf nutrient test saved");
      } else if (k === "soil") {
        await api("/api/feature2/ingest/soil", { method: "POST", json: { block_id: blockId, sampled_on: v("sampled_on", today), ph_h2o: num("ph_h2o"), cec: num("cec"),
          p_avail_ppm: num("p_avail_ppm"), c_org_pct: num("c_org_pct"), source: "manual", notes: v("notes") } });
        toast("Soil sample saved");
      } else if (k === "treatment") {
        await api("/api/feature2/treatments", { method: "POST", json: { block_id: blockId, applied_on: v("applied_on", today), category: v("category", "fertiliser"),
          product_name: v("product_name"), nutrient_focus: v("nutrient_focus"), dose_kg_per_palm: num("dose"), notes: v("notes") } });
        toast("Treatment saved");
      } else if (k === "feedback") {
        await api("/api/feature2/feedback", { method: "POST", json: { block_id: blockId, observed_on: v("observed_on", today), issue_category: v("issue", "nutrient_imbalance"),
          action_taken: v("action_taken"), outcome_status: v("outcome", "improved"), verified_yield_t_ha: num("yield_after"), notes: v("notes") } });
        toast("Field outcome saved");
      } else {
        if (!csvFile) { setBusy(false); return; }
        const fd = new FormData(); fd.append("estate_id", String(estateId)); fd.append("kind", csvKind); fd.append("file", csvFile);
        const r = await api<any>("/api/feature2/upload-csv", { method: "POST", body: fd });
        toast(`Uploaded ${r.rows_processed} rows (${r.blocks_created} new blocks)`); await reloadEstates();
      }
      onSaved(); onClose();
    } catch (x: any) { toast(x.message, true); } finally { setBusy(false); }
  };

  const blockSel = (
    <label className="field"><span>Block</span>
      <select className="input" value={blockId} onChange={(e) => setBlockId(Number(e.target.value))} data-testid="entry-block">
        {blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select></label>
  );
  const numIn = (name: string, label: string, step = "0.01", required = false) => (
    <label className="field" key={name}><span>{label}</span><input className="input" type="number" step={step} min={0} value={v(name)} onChange={set(name)} required={required} /></label>
  );
  const dateIn = (name: string, label: string) => (
    <label className="field"><span>{label}</span><input className="input" type="date" max={today} value={v(name, today)} onChange={set(name)} /></label>
  );
  return (
    <Modal title="Update field data" onClose={onClose} wide>
      <form className="grid" style={{ gap: 14 }} onSubmit={submit} data-testid="update-modal">
        <div className="seg" role="tablist" style={{ flexWrap: "wrap", alignSelf: "start" }}>
          {allowed.map((e) => <button type="button" key={e.k} className={k === e.k ? "on" : ""} onClick={() => switchTo(e.k)} data-testid={`entry-${e.k}`}>{e.label}</button>)}
        </div>
        {k === "harvest" && <div className="form-grid">{blockSel}
          {numIn("year", "Year", "1", true)}{numIn("month", "Month (1–12)", "1", true)}{numIn("yield_t_ha", "Harvest (t/Ha for the month)", "0.01", true)}</div>}
        {k === "leaf" && <><div className="small muted">Enter the lab results for the leaf sample. The app works out which nutrients are low.</div>
          <div className="form-grid">{blockSel}{dateIn("sampled_on", "Sample date")}
            {numIn("n_pct", "Nitrogen N (%)", "0.01", true)}{numIn("p_pct", "Phosphorus P (%)", "0.001", true)}{numIn("k_pct", "Potassium K (%)", "0.01", true)}
            {numIn("ca_pct", "Calcium Ca (%)", "0.01", true)}{numIn("mg_pct", "Magnesium Mg (%)", "0.01", true)}{numIn("b_ppm", "Boron B (ppm)", "0.1")}</div></>}
        {k === "soil" && <div className="form-grid">{blockSel}{dateIn("sampled_on", "Sample date")}
          {numIn("ph_h2o", "Soil pH", "0.01", true)}{numIn("cec", "CEC (cmol/kg)", "0.1")}{numIn("p_avail_ppm", "Available P (ppm)", "0.1")}{numIn("c_org_pct", "Organic carbon (%)", "0.01")}</div>}
        {k === "treatment" && <div className="form-grid">{blockSel}{dateIn("applied_on", "Applied on")}
          <label className="field"><span>Type</span><select className="input" value={v("category", "fertiliser")} onChange={set("category")}>
            <option value="fertiliser">Fertiliser</option><option value="biological">Biological</option><option value="ameliorant">Lime / soil conditioner</option><option value="pruning">Pruning</option><option value="other">Other</option></select></label>
          <label className="field"><span>Product</span><input className="input" value={v("product_name")} onChange={set("product_name")} placeholder="e.g. MOP (potash)" required maxLength={120} /></label>
          <label className="field"><span>For nutrient (optional)</span><input className="input" value={v("nutrient_focus")} onChange={set("nutrient_focus")} placeholder="e.g. K" maxLength={32} /></label>
          {numIn("dose", "Dose (kg per palm)", "0.1")}</div>}
        {k === "feedback" && <div className="form-grid">{blockSel}{dateIn("observed_on", "Checked on")}
          <label className="field"><span>Problem</span><select className="input" value={v("issue", "nutrient_imbalance")} onChange={set("issue")}>
            <option value="nutrient_imbalance">Low nutrients</option><option value="pollination_deficit">Poor pollination</option><option value="moisture_stress">Too dry / too wet</option><option value="pest_disease">Pest / disease</option><option value="other">Other</option></select></label>
          <label className="field"><span>Result</span><select className="input" value={v("outcome", "improved")} onChange={set("outcome")}>
            <option value="improved">Improved</option><option value="no_change">No change</option><option value="declined">Got worse</option><option value="pending">Not checked yet</option></select></label>
          <label className="field"><span>What was done</span><input className="input" value={v("action_taken")} onChange={set("action_taken")} placeholder="e.g. 2 kg MOP per palm" maxLength={300} /></label>
          {numIn("yield_after", "Harvest after (t/Ha, optional)")}</div>}
        {k === "csv" && <div className="form-grid">
          <label className="field"><span>What is in the file</span><select className="input" value={csvKind} onChange={(e) => setCsvKind(e.target.value as typeof csvKind)}>
            <option value="yields">Monthly harvest</option><option value="leaf_samples">Leaf nutrient tests</option><option value="treatments">Applied treatments</option></select></label>
          <label className="field"><span>CSV file</span><input className="input" type="file" accept=".csv,text/csv" onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)} required /></label>
        </div>}
        <div className="actions" style={{ justifyContent: "space-between" }}>
          {k === "csv" ? <button type="button" className="btn sm" onClick={() => download(`/api/feature2/csv-template/${csvKind}`, `agrinexa_${csvKind}_template.csv`)}><Download size={13} />Sample CSV</button> : <span />}
          <div style={{ display: "flex", gap: 8 }}><button type="button" className="btn" onClick={onClose}>Cancel</button>
            <button className="btn primary" disabled={busy} data-testid="entry-save">{k === "csv" ? <><Upload size={14} />Upload</> : "Save"}</button></div>
        </div>
      </form>
    </Modal>
  );
}

function VerifyButton({ fb, onDone }: { fb: F2Overview["recent_feedback"][number]; onDone(): void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ outcome_status: "improved", verified_yield_t_ha: fb.verified_yield_t_ha != null ? String(fb.verified_yield_t_ha) : "", notes: fb.notes });
  return (<>
    <button className="btn sm" onClick={() => setOpen(true)}>Check result</button>
    {open && <Modal title={`Field result · Block ${fb.block}`} onClose={() => setOpen(false)}>
      <form className="grid" style={{ gap: 12 }} onSubmit={async (e) => {
        e.preventDefault();
        try {
          await api(`/api/feature2/feedback/${fb.id}`, { method: "PATCH", json: { outcome_status: f.outcome_status, verified_yield_t_ha: f.verified_yield_t_ha ? Number(f.verified_yield_t_ha) : null, notes: f.notes } });
          toast("Result saved"); setOpen(false); onDone();
        } catch (x: any) { toast(x.message, true); }
      }}>
        <div className="form-grid">
          <label className="field"><span>Result</span><select className="input" value={f.outcome_status} onChange={(e) => setF({ ...f, outcome_status: e.target.value })}>
            <option value="improved">Improved</option><option value="no_change">No change</option><option value="declined">Got worse</option></select></label>
          <label className="field"><span>Harvest after (t/Ha)</span><input className="input" type="number" step="0.01" value={f.verified_yield_t_ha} onChange={(e) => setF({ ...f, verified_yield_t_ha: e.target.value })} /></label>
        </div>
        <label className="field"><span>Notes</span><input className="input" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
        <div className="actions"><button className="btn primary">Save result</button></div>
      </form>
    </Modal>}
  </>);
}

// ---------------------------------------------------------------- block detail (two dropdown sections)
function Section({ title, icon, open, onToggle, testid, children }: { title: string; icon: ReactNode; open: boolean; onToggle(): void; testid: string; children: ReactNode }) {
  return (
    <div className={`m2-acc${open ? " open" : ""}`} data-testid={testid}>
      <button type="button" className="m2-acc-head" onClick={onToggle} aria-expanded={open}>{icon}<b>{title}</b><ChevronDown size={16} className="chev" /></button>
      {open && <div className="m2-acc-body">{children}</div>}
    </div>
  );
}

function BlockDetail({ row, det, unit, estateId, canLeaf, onLeaf, onClose }: {
  row: BlockRow | null; det: any; unit: string; estateId: number | null; canLeaf: boolean; onLeaf(id: number): void; onClose(): void;
}) {
  const navigate = useNavigate();
  const [open, setOpen] = useState({ harvest: false, leaf: false });
  const id: number | undefined = row?.block_id ?? det?.block?.id;
  const leaf = row?.leaf ?? null;
  const soil = row?.soil_latest ?? null;
  const monthly: any[] = det?.yields ?? [];
  const annual: any[] = det?.cohort_annual ?? [];
  const ph = soil?.ph_h2o ?? null;
  return (
    <Modal title={`Block ${row?.code ?? det?.block?.code ?? ""}`} onClose={onClose} wide>
      <div className="grid" style={{ gap: 12 }} data-testid="m2-detail">
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn sm primary" onClick={() => navigate(`/simulator?block_id=${id}`)}><Lightbulb size={14} />Block Solutions (M3)</button>
          <button className="btn sm" onClick={() => navigate(`/inspection?block_id=${id}&tab=queue`)}><ScanSearch size={14} />Flag for Inspection (M4)</button>
          {estateId && <Link className="btn sm ghost" to={`/pollination/observations?estate_id=${estateId}&block=${id}`}><Images size={14} />Photos (M1)</Link>}
          {id && <button className="btn sm ghost" style={{ marginLeft: "auto" }} data-testid="export-block"
            title="Everything for this block: harvest history, leaf tests, soil, treatments, photos and solutions"
            onClick={() => download(`/api/feature2/blocks/${id}/export.csv`, `agrinexa_block_${row?.code ?? det?.block?.code ?? id}.csv`)}>
            <Download size={14} />Download Block {row?.code ?? det?.block?.code ?? ""} (CSV)</button>}
        </div>
        <div className="small muted">Planted <b>{det?.block?.planting_year ?? row?.planting_year ?? "–"}</b> · Age <b>{row?.plant_age_years != null ? `${row.plant_age_years} years` : "–"}</b> · Area <b>{det?.block?.area_ha ?? row?.area_ha ?? "–"} Ha</b></div>

        <Section title="Harvest & Expected Output" icon={<TrendingUp size={16} />} open={open.harvest} onToggle={() => setOpen((o) => ({ ...o, harvest: !o.harvest }))} testid="acc-yield">
          <div className="m2-facts">
            <div><span>Latest harvest</span><b>{row?.latest_yield_t_ha != null ? `${fmt(row.latest_yield_t_ha, 2)} ${unit}` : "–"}</b><small>{row?.latest_year_month ?? ""}</small></div>
            <div><span>12-month average</span><b>{row?.avg_12m_t_ha != null ? `${fmt(row.avg_12m_t_ha, 2)} ${unit}` : "–"}</b></div>
            <div><span>Expected next month</span><b>{row?.forecast_next_t_ha != null ? `${fmt(row.forecast_next_t_ha, 2)} ${unit}` : "–"}</b>
              <small>{row?.forecast_next_t_ha != null ? row.forecast_target ?? "" : "Not enough harvest history"}</small></div>
          </div>
          {!det ? <Spinner label="Loading harvest history" /> : monthly.length > 0 ? (
            <AreaChart label="Monthly harvest" unit=" t/Ha" height={170} data={monthly.map((y) => ({ label: y.ym.slice(2), value: y.yield_t_ha }))} />
          ) : annual.length > 0 ? (
            <AreaChart label="Yearly harvest" unit=" t/Ha/yr" height={170} data={annual.map((a) => ({ label: String(a.year), value: a.yield_t_ha }))} />
          ) : <Empty title="No harvest records for this block" />}
          <div><Link to={`/simulator?block_id=${id}`} className="small" style={{ fontWeight: 600 }}>View Block Solutions (M3) →</Link></div>
        </Section>

        <Section title="Leaf Nutrients & Soil" icon={<Leaf size={16} />} open={open.leaf} onToggle={() => setOpen((o) => ({ ...o, leaf: !o.leaf }))} testid="acc-dris">
          {!leaf ? <div className="small muted">No leaf test recorded for this block yet.</div> : (<>
            <div className="small muted">Latest leaf test: <b>{fmtDate(leaf.sampled_on)}</b></div>
            <div className="m2-nut-list" data-testid="nutrient-list">
              {NUTRIENTS.map(([k, name, field, u, d]) => {
                const val = leaf[field] as number | null; const st = NUT_BADGE[leaf.statuses[k]];
                return (<div key={k}><b>{name}</b><span className="muted small">{val != null ? `${fmt(val, d)} ${u}` : "not tested"}</span>
                  {st ? <span className={`badge ${st[0]}`}>{st[1]}</span> : <span className="badge outline">–</span>}</div>);
              })}
            </div>
          </>)}
          <div className="m2-nut-list">
            <div><b>Soil pH &amp; CEC</b><span className="muted small">{soil ? `pH ${fmt(ph, 2)} · CEC ${fmt(soil.cec, 1)} (${soil.sampling_year})` : "No soil sample yet"}</span>
              {ph != null ? <span className={`badge ${ph < 4.5 ? "warn" : "good"}`}>{ph < 4.5 ? "Acidic" : "Normal"}</span> : <span className="badge outline">–</span>}</div>
          </div>
          {canLeaf && id && <div><button className="btn sm" onClick={() => onLeaf(id)}><Plus size={14} />Update leaf test</button></div>}
        </Section>
      </div>
    </Modal>
  );
}
