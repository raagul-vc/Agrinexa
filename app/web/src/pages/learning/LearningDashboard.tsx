import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  Activity, Brain, CheckCircle2, ChevronDown, ChevronRight, Cpu, Database, Download, FlaskConical, Images, Leaf, Lightbulb, Plus, RefreshCw, ScanSearch, Search, TrendingUp, Upload,
} from "lucide-react";
import { api, download } from "../../api";
import { AreaChart, BarChart } from "../../charts";
import { useAuth, useDeepLinkBlock, useEstate, useLoad, useToast } from "../../state";
import { Card, DataBadge, Empty, ErrorBox, Kpi, Modal, PageHead, Spinner, fmt, fmtDate, human } from "../../ui";

interface BlockRow {
  block_id: number; code: string; planting_year: number | null; plant_age_years: number | null;
  area_ha: number | null; plant_status: string | null; yield_months: number;
  latest_year_month: string | null; latest_yield_t_ha: number | null; avg_12m_t_ha: number | null;
  yoy_change_pct: number | null; peer_median_t_ha: number | null; vs_peer_pct: number | null;
  forecast_target: string | null; forecast_next_t_ha: number | null; forecast_note: string | null;
  forecast_low?: number | null; forecast_high?: number | null;
  cohort_extra?: { abw_kg: number | null; bunch_no: number | null; fert_kg_palm: number | null; water_deficit_mm: number | null } | null;
  leaf: {
    sampling_year: number; sampled_on: string; n_pct: number; p_pct: number; k_pct: number;
    ca_pct: number; mg_pct: number; b_ppm: number | null; dris_nbi: number;
    most_limiting: string; indices: Record<string, number>; statuses: Record<string, string>;
  } | null;
  soil_count: number;
  soil_latest?: { sampling_year: number; ph_h2o: number | null; p_avail_ppm: number | null; cec: number | null } | null;
  treatments_count: number;
  last_treatment: { applied_on: string; product: string; nutrient_focus: string } | null;
  feedback_count: number; verified_feedback_count: number;
  f1_pollination: { f1_captures: number; f1_flowers_per_capture: number | null; male_tags?: number; female_tags?: number; sex_ratio_female_pct?: number | null; weevils_per_spikelet: number | null; fruit_set_pct: number | null };
  signal_status: "attention" | "balanced" | "no_data"; // used only to hide blocks without evidence
}

interface F2Overview {
  estate: { id: number; name: string; data_class: string };
  yield_mode?: "monthly" | "annual";
  yield_unit?: string;
  kpis: {
    blocks_total: number; yield_records: number; avg_12m_yield_t_ha: number | null;
    forecast_ready_blocks: number; below_peer_blocks: number; nutrient_risk_blocks: number;
    leaf_samples: number; soil_samples: number; treatments_logged: number;
    feedback_total: number; feedback_verified: number;
  };
  model: { id: number | null; name: string; status: string; metrics: Record<string, any> };
  forecast_interval?: { coverage: number | null; basis: string } | null;
  monthly_series: { ym: string; mean_t_ha: number; blocks_reporting: number; rain_mm: number | null }[];
  age_curve: { age: number; estate_median_t_ha: number | null; reference_median_t_ha: number | null }[];
  blocks: BlockRow[];
  recent_treatments: {
    id: number; block: string; block_id: number; applied_on: string; category: string;
    product_name: string; nutrient_focus: string; dose_kg_per_palm: number | null; area_treated_ha: number | null; notes: string;
  }[];
  recent_feedback: {
    id: number; block: string; block_id: number; observed_on: string; issue_category: string;
    action_taken: string; outcome_status: string; verified_yield_t_ha: number | null; recommendation_helpful: boolean | null; notes: string;
  }[];
}

interface ModelsResp {
  models: {
    id: number; name: string; lifecycle: string; status: string; live: boolean;
    metrics: Record<string, any>; notes: string; created_at: string; activated_at: string | null;
  }[];
}

type TabKey = "overview" | "actions" | "models";
type ModalKind = null | "yield" | "leaf" | "treatment" | "feedback" | "verify_feedback" | "csv";

const NUT_TONE: Record<string, string> = { optimal: "good", low: "bad", high: "warn", missing: "outline" };
const OUTCOME_TONE: Record<string, string> = { improved: "good", pending: "info", no_change: "warn", declined: "bad" };

export default function LearningDashboard() {
  const { estates, estate, estateId, setEstateId, reload: reloadEstates } = useEstate();
  const { can } = useAuth();
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const linkBlock = useDeepLinkBlock();
  const [tab, setTab] = useState<TabKey>(() => { const t = sp.get("tab"); return t === "treatments" || t === "actions" ? "actions" : t === "models" ? "models" : "overview"; });
  const [modal, setModal] = useState<ModalKind>(null);
  const [detailBlockId, setDetailBlockId] = useState<number | null>(null);
  const [busyImport, setBusyImport] = useState(false);
  const [busyRetrain, setBusyRetrain] = useState(false);

  const { data, error, loading, reload } = useLoad(
    () => (estateId ? api<F2Overview>(`/api/feature2/overview?estate_id=${estateId}`) : Promise.resolve(null)),
    [estateId],
  );
  const { data: modResp, reload: reloadModels } = useLoad(() => api<ModelsResp>("/api/feature2/models"), []);
  const { data: blockDet } = useLoad(
    () => (detailBlockId ? api<any>(`/api/feature2/blocks/${detailBlockId}`) : Promise.resolve(null)),
    [detailBlockId],
  );

  const today = new Date().toISOString().slice(0, 10);
  const blocks = estate?.blocks ?? [];
  const defaultBlockId = blocks[0]?.id ?? 0;

  const [yForm, setYForm] = useState({ block_id: 0, year: 2025, month: 1, yield_t_ha: "1.45" });
  const [lForm, setLForm] = useState({ block_id: 0, sampled_on: today, n_pct: "2.45", p_pct: "0.155", k_pct: "0.95", ca_pct: "0.60", mg_pct: "0.25", b_ppm: "18" });
  const [tForm, setTForm] = useState({ block_id: 0, applied_on: today, category: "fertiliser", product_name: "MOP (KCl)", nutrient_focus: "K", dose_kg_per_palm: "2.0", notes: "" });
  const [fForm, setFForm] = useState({ block_id: 0, observed_on: today, issue_category: "nutrient_imbalance", action_taken: "", outcome_status: "improved", verified_yield_t_ha: "", notes: "" });
  const [csvKind, setCsvKind] = useState<"yields" | "leaf_samples" | "treatments">("yields");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [vfForm, setVfForm] = useState({ id: 0, block: "", outcome_status: "improved", verified_yield_t_ha: "", notes: "" });
  const [blockQuery, setBlockQuery] = useState("");
  const [showEmpty, setShowEmpty] = useState(false);
  const emptyBlocks = (data?.blocks ?? []).filter((b) => b.signal_status === "no_data").length;

  const visibleBlocks = (data?.blocks ?? []).filter((b) => {
    // blocks without yield / leaf / pollination evidence are hidden unless asked for (or searched by code)
    if (!showEmpty && !blockQuery.trim() && b.signal_status === "no_data") return false;
    if (blockQuery.trim() && !b.code.toLowerCase().includes(blockQuery.trim().toLowerCase())) return false;
    return true;
  });

  const openModal = (k: ModalKind) => {
    const bid = defaultBlockId;
    if (k === "yield") setYForm((s) => ({ ...s, block_id: bid }));
    if (k === "leaf") setLForm((s) => ({ ...s, block_id: bid }));
    if (k === "treatment") setTForm((s) => ({ ...s, block_id: bid }));
    if (k === "feedback") setFForm((s) => ({ ...s, block_id: bid }));
    if (k === "csv") setCsvFile(null);
    setModal(k);
  };

  // Deep link from Module 4 (`?block_id=..&tab=treatments`) or elsewhere: select the block once its estate is loaded.
  useEffect(() => {
    if (!linkBlock || !data || data.estate.id !== estateId) return;
    if (sp.get("tab") === "treatments") {
      setTab("actions");
      if (can("admin", "manager", "agronomist", "worker")) { setTForm((f) => ({ ...f, block_id: linkBlock })); setModal("treatment"); }
      else setDetailBlockId(linkBlock);
    } else setDetailBlockId(linkBlock);
    setSp({}, { replace: true });
  }, [linkBlock, data]); // eslint-disable-line react-hooks/exhaustive-deps

  async function importEstateSource(endpoint: string, summaryFn: (r: any) => string) {
    setBusyImport(true);
    try {
      const res = await api<any>(endpoint, { method: "POST", json: {} });
      toast(summaryFn(res));
      await reloadEstates();
      setEstateId(res.estate_id);
      reload();
    } catch (x: any) {
      toast(x.message, true);
    } finally {
      setBusyImport(false);
    }
  }

  async function triggerRetrain() {
    setBusyRetrain(true);
    try {
      const res = await api<any>("/api/feature2/retrain", { method: "POST", json: { estate_id: estateId } });
      toast(`Candidate created: ${res.name} (MAE ${res.metrics.test_mae})`);
      reloadModels();
      reload();
    } catch (x: any) {
      toast(x.message, true);
    } finally {
      setBusyRetrain(false);
    }
  }

  if (error) return <ErrorBox msg={error} />;

  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead
        eyebrow={<><Brain size={14} />Module 2 · Field Environment &amp; Nutrition</>}
        title="Field Environment & Nutrition"
        sub={<>{estate?.name ?? "Select an estate"} {estate && <DataBadge c={estate.data_class} />}</>}
        actions={
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {can("admin", "manager", "agronomist") && (
              <button className="btn sm" disabled={busyImport} onClick={() => openModal("csv")}><Upload size={14} />Upload CSV</button>
            )}
            {can("admin", "manager", "agronomist", "worker") && blocks.length > 0 && (
              <>
                {can("admin", "agronomist") && <button className="btn sm" onClick={() => openModal("leaf")}><Leaf size={14} />Log leaf sample</button>}
                <button className="btn sm" onClick={() => openModal("yield")}><Plus size={14} />Log yield</button>
                <button className="btn sm" onClick={() => openModal("treatment")}><Plus size={14} />Log treatment</button>
                <button className="btn primary sm" onClick={() => openModal("feedback")}><CheckCircle2 size={14} />Log feedback</button>
              </>
            )}
          </div>
        }
      />

      {/* Sub-navigation bar */}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", borderBottom: "1px solid var(--line)", paddingBottom: 10 }}>
        {([
          ["overview", "Blocks & Environment", TrendingUp],
          ["actions", "Treatments & Feedback", FlaskConical],
          ["models", "Self-Learning Models", Cpu],
        ] as const).map(([k, label, Icon]) => (
          <button key={k} className={`btn sm ${tab === k ? "primary" : "ghost"}`} onClick={() => setTab(k)}>
            <Icon size={14} />{label}
          </button>
        ))}
      </div>

      {!data || loading ? <Spinner /> : (<>
        {/* Onboarding banner when selected estate has no Module 2 history */}
        {data.kpis.yield_records === 0 && (
          <Card title="No yield history loaded for this estate" icon={<Database size={16} />}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
              <p className="muted small" style={{ margin: 0, maxWidth: 620 }}>
                {data.kpis.treatments_logged > 0
                  ? `This estate already holds ${fmt(data.kpis.treatments_logged)} treatments, ${data.kpis.leaf_samples} leaf labs, and ${data.kpis.soil_samples} soil labs. Upload a block yield CSV or log yields to enable yield forecasting.`
                  : "Switch to a loaded estate below, upload your estate CSV, or import the audited Estate 1 / Estate 2 records."}
              </p>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {estates.filter((e) => e.data_class === "real" && e.id !== estateId).map((e) => (
                  <button key={e.id} className="btn primary sm" onClick={() => setEstateId(e.id)}>
                    <Database size={14} />Open {e.name}
                  </button>
                ))}
                {can("admin", "manager", "agronomist") && (
                  <>
                    <button className="btn sm" disabled={busyImport} onClick={() => openModal("csv")}><Upload size={14} />Upload CSV</button>
                    {!estates.some((e) => e.name === "Estate 1" || e.name === "Division A Historical Estate") && (
                      <button className="btn sm" disabled={busyImport} onClick={() => importEstateSource("/api/feature2/import-t1", (r) => `Imported ${r.estate_name}: ${r.yield_rows_added} yield rows, ${r.leaf_records_added} leaf events`)}>
                        <Database size={14} />{busyImport ? "Importing…" : "Estate 1 (Monthly)"}
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          </Card>
        )}

        {/* Top 4 KPIs */}
        <div className="grid g-4">
          <Kpi icon={<TrendingUp size={20} />} label={data.yield_mode === "annual" ? "Latest cohort mean yield" : "12-month mean yield"}
            value={data.kpis.avg_12m_yield_t_ha != null ? `${fmt(data.kpis.avg_12m_yield_t_ha, 2)} ${data.yield_unit ?? "t/Ha"}` : "–"}
            hint={`${fmt(data.kpis.yield_records)} ${data.yield_mode === "annual" ? "cohort-years" : "block-months"} · ${data.kpis.blocks_total} blocks`} />
          <Kpi icon={<Brain size={20} />} label="Forecast-ready blocks"
            value={`${data.kpis.forecast_ready_blocks} / ${data.kpis.blocks_total}`}
            hint={data.model.metrics?.test_mae != null ? `Active MAE ${fmt(data.model.metrics.test_mae, 3)} ${data.yield_unit ?? "t/Ha"}` : "Ridge baseline"}
            tone="blue" />
          <Kpi icon={<Leaf size={20} />} label="Blocks with leaf lab"
            value={`${data.blocks.filter((b) => b.leaf).length} / ${data.kpis.blocks_total}`}
            hint={`${data.kpis.leaf_samples} leaf labs · ${data.kpis.soil_samples} soil labs`} />
          <Kpi icon={<Activity size={20} />} label="Treatments & feedback"
            value={`${data.kpis.treatments_logged} / ${data.kpis.feedback_verified}`}
            hint={`${data.kpis.leaf_samples} leaf labs · ${data.kpis.feedback_total} total feedback`} />
        </div>

        {/* TAB 1: BLOCKS & ENVIRONMENT - neutral block grid */}
        {tab === "overview" && (
          <>
            <div className="card card-pad" style={{ display: "grid", gap: 12 }} data-testid="m2-blocks">
              <div className="sol-bar">
                <label className="sol-search"><Search size={15} />
                  <input className="input" placeholder="Search Block ID (e.g. B001)" value={blockQuery} onChange={(e) => setBlockQuery(e.target.value)}
                    aria-label="Search block" data-testid="m2-search" /></label>
                {emptyBlocks > 0 && (
                  <button className={`btn sm ${showEmpty ? "primary" : ""}`} onClick={() => setShowEmpty((v) => !v)}
                    title="Blocks with no yield, leaf-lab or pollination evidence">
                    {showEmpty ? "Hide" : "Show"} {emptyBlocks} without yield / leaf data
                  </button>
                )}
                <span className="small muted" style={{ marginLeft: "auto" }}>{visibleBlocks.length} of {data.blocks.length} blocks</span>
                {estateId && (
                  <button className="btn sm" onClick={() => download(`/api/feature2/export.csv?estate_id=${estateId}`, `agrinexa_module2_estate_${estateId}.csv`)}>
                    <Download size={13} />Export CSV
                  </button>
                )}
              </div>
              {!visibleBlocks.length ? <Empty title={!data.blocks.length ? "No blocks in estate" : emptyBlocks === data.blocks.length && !showEmpty ? `None of the ${data.blocks.length} blocks has yield or leaf data yet` : "No blocks match your search"} /> : (
                <div className="m2-grid" data-testid="m2-grid">
                  {visibleBlocks.map((b) => (
                    <button key={b.block_id} type="button" className="m2-tile" onClick={() => setDetailBlockId(b.block_id)} data-testid="m2-block">
                      <div className="top"><b>Block {b.code}</b>{b.plant_age_years != null && <span>{b.plant_age_years}y</span>}</div>
                      <div className="row"><span>Latest yield</span><b>{b.latest_yield_t_ha != null ? `${fmt(b.latest_yield_t_ha, 2)} ${data.yield_unit ?? "t/Ha"}` : "–"}</b></div>
                      <div className="row"><span>Leaf lab</span><b>{b.leaf ? b.leaf.sampling_year : <span className="muted">No lab yet</span>}</b></div>
                      <em>Open details <ChevronRight size={12} style={{ verticalAlign: -2 }} /></em>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="grid g-main">
              <Card title={data.yield_mode === "annual" ? "Annual estate FFB yield" : "Monthly estate FFB yield"} sub={`${data.yield_unit ?? "t/Ha"} mean across reporting blocks`} icon={<TrendingUp size={16} />}>
                {data.monthly_series.length ? (
                  <AreaChart
                    label="Mean estate yield"
                    unit={` ${data.yield_unit ?? "t/Ha"}`}
                    data={data.monthly_series.map((m) => ({
                      label: m.ym.length > 4 ? m.ym.slice(2) : m.ym,
                      value: m.mean_t_ha,
                      sub: `${m.blocks_reporting} blocks${m.rain_mm != null ? ` · ${fmt(m.rain_mm, 0)} mm rain` : ""}`,
                    }))}
                  />
                ) : <Empty title="No yield records yet" />}
              </Card>

              <Card title="Age-peer curve" sub={data.yield_mode === "annual" ? "Median yield by age on this estate" : "This estate vs Estate 1 trained reference (42 blocks)"} icon={<Activity size={16} />}>
                {data.age_curve.some((a) => a.reference_median_t_ha != null || a.estate_median_t_ha != null) ? (
                  <BarChart
                    label="Yield by palm age"
                    unit=" t/Ha"
                    height={240}
                    data={data.age_curve.map((a) => ({
                      label: `${a.age}y`,
                      value: a.estate_median_t_ha ?? a.reference_median_t_ha ?? 0,
                      sub: a.reference_median_t_ha != null ? `Ref curve: ${fmt(a.reference_median_t_ha, 2)} t/Ha` : undefined,
                    }))}
                  />
                ) : <Empty title="No age curve data" />}
              </Card>
            </div>
          </>
        )}


        {/* TAB 3: TREATMENTS & FEEDBACK */}
        {tab === "actions" && (
          <div className="grid g-2" style={{ gap: 20 }}>
            <Card
              title="Fertiliser & biological treatment log"
              sub={`${data.recent_treatments.length} recent`}
              right={can("admin", "manager", "agronomist", "worker") && blocks.length > 0 && (
                <button className="btn sm" onClick={() => openModal("treatment")}><Plus size={14} />Add</button>
              )}
              pad={false}
            >
              {!data.recent_treatments.length ? <Empty title="No treatments logged yet" /> : (
                <div className="table-wrap"><table className="t">
                  <thead><tr><th>Date</th><th>Block</th><th>Product</th><th>Nutrient</th><th>Dose</th></tr></thead>
                  <tbody>
                    {data.recent_treatments.map((tr) => (
                      <tr key={tr.id}>
                        <td className="small">{fmtDate(tr.applied_on)}</td>
                        <td className="strong">{tr.block}</td>
                        <td><b>{tr.product_name}</b><div className="small muted">{tr.category}</div></td>
                        <td><span className="badge info">{tr.nutrient_focus}</span></td>
                        <td className="num">{tr.dose_kg_per_palm != null ? `${tr.dose_kg_per_palm} kg/palm` : "–"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </Card>

            <Card
              title="Verified field feedback (self-learning ground truth)"
              sub={`${data.kpis.feedback_verified} verified`}
              right={can("admin", "manager", "agronomist", "worker") && blocks.length > 0 && (
                <button className="btn sm" onClick={() => openModal("feedback")}><Plus size={14} />Add</button>
              )}
              pad={false}
            >
              {!data.recent_feedback.length ? <Empty title="No field feedback recorded yet" /> : (
                <div className="table-wrap"><table className="t">
                  <thead><tr><th>Date</th><th>Block</th><th>Issue</th><th>Outcome</th><th>Verified Yield</th><th></th></tr></thead>
                  <tbody>
                    {data.recent_feedback.map((fb) => (
                      <tr key={fb.id}>
                        <td className="small">{fmtDate(fb.observed_on)}</td>
                        <td className="strong">{fb.block}</td>
                        <td>{human(fb.issue_category)}{fb.action_taken && <div className="small muted">{fb.action_taken}</div>}</td>
                        <td><span className={`badge ${OUTCOME_TONE[fb.outcome_status] ?? ""}`}>{human(fb.outcome_status)}</span></td>
                        <td className="num">{fb.verified_yield_t_ha != null ? `${fmt(fb.verified_yield_t_ha, 2)} t/Ha` : "–"}</td>
                        <td>
                          {can("admin", "manager", "agronomist", "worker") && fb.outcome_status === "pending" && (
                            <button className="btn sm" onClick={() => {
                              setVfForm({ id: fb.id, block: fb.block, outcome_status: "improved", verified_yield_t_ha: fb.verified_yield_t_ha != null ? String(fb.verified_yield_t_ha) : "", notes: fb.notes });
                              setModal("verify_feedback");
                            }}>Verify</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </Card>
          </div>
        )}

        {/* TAB 4: SELF-LEARNING MODELS */}
        {tab === "models" && (
          <Card
            title="Yield model registry & self-learning retraining"
            sub="Candidates require admin approval before becoming active"
            icon={<Cpu size={16} />}
            right={can("admin") && (
              <button className="btn primary sm" disabled={busyRetrain} onClick={triggerRetrain}>
                <RefreshCw size={14} className={busyRetrain ? "spin" : ""} />{busyRetrain ? "Training…" : "Retrain candidate"}
              </button>
            )}
            pad={false}
          >
            {!modResp?.models.length ? <Empty title="No Module 2 models registered yet" /> : (
              <div className="table-wrap"><table className="t">
                <thead><tr><th>Model Name</th><th>Lifecycle</th><th>Holdout MAE</th><th>R²</th><th>RMSE</th><th>Notes</th><th>Action</th></tr></thead>
                <tbody>
                  {modResp.models.map((m) => (
                    <tr key={m.id}>
                      <td className="strong">{m.name}<div className="small muted">{m.metrics.source}</div></td>
                      <td><span className={`badge ${m.lifecycle === "active" ? "good" : m.lifecycle === "candidate" ? "brand" : "outline"}`}>{m.lifecycle}</span></td>
                      <td className="num strong">{fmt(m.metrics.test_mae, 4)}</td>
                      <td className="num">{fmt(m.metrics.test_r2, 3)}</td>
                      <td className="num">{fmt(m.metrics.test_rmse, 4)}</td>
                      <td className="small muted">{m.notes}</td>
                      <td>
                        {can("admin") && m.lifecycle !== "active" && (
                          <button className="btn sm" onClick={async () => {
                            try {
                              await api(`/api/feature2/models/${m.id}/activate`, { method: "POST" });
                              toast(`Activated ${m.name}`); reloadModels(); reload();
                            } catch (x: any) { toast(x.message, true); }
                          }}>Activate</button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            )}
          </Card>
        )}
      </>)}

      {/* BLOCK DETAIL MODAL: two dropdown sections */}
      {detailBlockId && (
        <BlockDetail row={data?.blocks.find((x) => x.block_id === detailBlockId) ?? null} det={blockDet} unit={data?.yield_unit ?? "t/Ha"}
          coverage={data?.forecast_interval?.coverage ?? null} basis={data?.forecast_interval?.basis}
          estateId={estateId} canLeaf={can("admin", "agronomist")}
          onLeaf={(id) => { setDetailBlockId(null); setLForm((f) => ({ ...f, block_id: id })); setModal("leaf"); }}
          onClose={() => setDetailBlockId(null)} />
      )}

      {/* LOG YIELD MODAL */}
      {modal === "yield" && (
        <Modal title="Log monthly block yield" onClose={() => setModal(null)}>
          <form className="grid" style={{ gap: 12 }} onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/api/feature2/yields", { method: "POST", json: { ...yForm, yield_t_ha: Number(yForm.yield_t_ha) } });
              toast("Yield saved"); setModal(null); reload();
            } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Block</span>
                <select className="input" value={yForm.block_id} onChange={(e) => setYForm({ ...yForm, block_id: Number(e.target.value) })}>
                  {blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}
                </select>
              </label>
              <label className="field"><span>Year</span><input className="input" type="number" value={yForm.year} onChange={(e) => setYForm({ ...yForm, year: Number(e.target.value) })} /></label>
              <label className="field"><span>Month (1–12)</span><input className="input" type="number" min={1} max={12} value={yForm.month} onChange={(e) => setYForm({ ...yForm, month: Number(e.target.value) })} /></label>
              <label className="field"><span>Yield (t/Ha/month)</span><input className="input" type="number" step="0.01" min={0} value={yForm.yield_t_ha} onChange={(e) => setYForm({ ...yForm, yield_t_ha: e.target.value })} required /></label>
            </div>
            <div className="actions"><button type="submit" className="btn primary">Save yield</button></div>
          </form>
        </Modal>
      )}

      {/* LOG LEAF SAMPLE MODAL */}
      {modal === "leaf" && (
        <Modal title="Log foliar lab sample (auto Beaufils DRIS)" onClose={() => setModal(null)}>
          <form className="grid" style={{ gap: 12 }} onSubmit={async (e) => {
            e.preventDefault();
            try {
              const r = await api<any>("/api/feature2/leaf-samples", {
                method: "POST",
                json: {
                  block_id: lForm.block_id, sampled_on: lForm.sampled_on,
                  n_pct: Number(lForm.n_pct), p_pct: Number(lForm.p_pct), k_pct: Number(lForm.k_pct),
                  ca_pct: Number(lForm.ca_pct), mg_pct: Number(lForm.mg_pct), b_ppm: lForm.b_ppm ? Number(lForm.b_ppm) : null,
                },
              });
              toast(`Saved leaf lab · NBI ${r.dris_nbi} · Limiting: ${r.most_limiting}`); setModal(null); reload();
            } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Block</span><select className="input" value={lForm.block_id} onChange={(e) => setLForm({ ...lForm, block_id: Number(e.target.value) })}>{blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select></label>
              <label className="field"><span>Sampled date</span><input className="input" type="date" value={lForm.sampled_on} onChange={(e) => setLForm({ ...lForm, sampled_on: e.target.value })} /></label>
              <label className="field"><span>N (%)</span><input className="input" type="number" step="0.01" value={lForm.n_pct} onChange={(e) => setLForm({ ...lForm, n_pct: e.target.value })} required /></label>
              <label className="field"><span>P (%)</span><input className="input" type="number" step="0.001" value={lForm.p_pct} onChange={(e) => setLForm({ ...lForm, p_pct: e.target.value })} required /></label>
              <label className="field"><span>K (%)</span><input className="input" type="number" step="0.01" value={lForm.k_pct} onChange={(e) => setLForm({ ...lForm, k_pct: e.target.value })} required /></label>
              <label className="field"><span>Ca (%)</span><input className="input" type="number" step="0.01" value={lForm.ca_pct} onChange={(e) => setLForm({ ...lForm, ca_pct: e.target.value })} required /></label>
              <label className="field"><span>Mg (%)</span><input className="input" type="number" step="0.01" value={lForm.mg_pct} onChange={(e) => setLForm({ ...lForm, mg_pct: e.target.value })} required /></label>
              <label className="field"><span>Boron (ppm)</span><input className="input" type="number" step="0.1" value={lForm.b_ppm} onChange={(e) => setLForm({ ...lForm, b_ppm: e.target.value })} /></label>
            </div>
            <div className="actions"><button type="submit" className="btn primary">Compute DRIS & save</button></div>
          </form>
        </Modal>
      )}

      {/* LOG TREATMENT MODAL */}
      {modal === "treatment" && (
        <Modal title="Log fertiliser or biological treatment" onClose={() => setModal(null)}>
          <form className="grid" style={{ gap: 12 }} onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/api/feature2/treatments", {
                method: "POST",
                json: { ...tForm, dose_kg_per_palm: tForm.dose_kg_per_palm ? Number(tForm.dose_kg_per_palm) : null },
              });
              toast("Treatment logged"); setModal(null); reload();
            } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Block</span><select className="input" value={tForm.block_id} onChange={(e) => setTForm({ ...tForm, block_id: Number(e.target.value) })}>{blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select></label>
              <label className="field"><span>Applied on</span><input className="input" type="date" value={tForm.applied_on} onChange={(e) => setTForm({ ...tForm, applied_on: e.target.value })} /></label>
              <label className="field"><span>Category</span><select className="input" value={tForm.category} onChange={(e) => setTForm({ ...tForm, category: e.target.value })}><option value="fertiliser">Fertiliser</option><option value="biological">Biological</option><option value="ameliorant">Ameliorant</option><option value="pruning">Pruning</option><option value="other">Other</option></select></label>
              <label className="field"><span>Product name</span><input className="input" value={tForm.product_name} onChange={(e) => setTForm({ ...tForm, product_name: e.target.value })} required /></label>
              <label className="field"><span>Nutrient focus</span><input className="input" value={tForm.nutrient_focus} onChange={(e) => setTForm({ ...tForm, nutrient_focus: e.target.value })} /></label>
              <label className="field"><span>Dose (kg / palm)</span><input className="input" type="number" step="0.1" value={tForm.dose_kg_per_palm} onChange={(e) => setTForm({ ...tForm, dose_kg_per_palm: e.target.value })} /></label>
            </div>
            <div className="actions"><button type="submit" className="btn primary">Save treatment</button></div>
          </form>
        </Modal>
      )}

      {/* LOG FEEDBACK MODAL */}
      {modal === "feedback" && (
        <Modal title="Log verified field feedback" onClose={() => setModal(null)}>
          <form className="grid" style={{ gap: 12 }} onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/api/feature2/feedback", {
                method: "POST",
                json: {
                  ...fForm,
                  verified_yield_t_ha: fForm.verified_yield_t_ha ? Number(fForm.verified_yield_t_ha) : null,
                },
              });
              toast("Verified feedback logged"); setModal(null); reload();
            } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Block</span><select className="input" value={fForm.block_id} onChange={(e) => setFForm({ ...fForm, block_id: Number(e.target.value) })}>{blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select></label>
              <label className="field"><span>Observed on</span><input className="input" type="date" value={fForm.observed_on} onChange={(e) => setFForm({ ...fForm, observed_on: e.target.value })} /></label>
              <label className="field"><span>Issue category</span><select className="input" value={fForm.issue_category} onChange={(e) => setFForm({ ...fForm, issue_category: e.target.value })}><option value="nutrient_imbalance">Nutrient imbalance</option><option value="pollination_deficit">Pollination deficit</option><option value="moisture_stress">Moisture stress</option><option value="pest_disease">Pest / disease</option><option value="other">Other</option></select></label>
              <label className="field"><span>Outcome</span><select className="input" value={fForm.outcome_status} onChange={(e) => setFForm({ ...fForm, outcome_status: e.target.value })}><option value="improved">Improved</option><option value="no_change">No change</option><option value="declined">Declined</option><option value="pending">Pending</option></select></label>
              <label className="field"><span>Action taken</span><input className="input" value={fForm.action_taken} onChange={(e) => setFForm({ ...fForm, action_taken: e.target.value })} placeholder="e.g. Applied 2 kg MOP/palm" /></label>
              <label className="field"><span>Verified post-action yield (t/Ha)</span><input className="input" type="number" step="0.01" value={fForm.verified_yield_t_ha} onChange={(e) => setFForm({ ...fForm, verified_yield_t_ha: e.target.value })} /></label>
            </div>
            <div className="actions"><button type="submit" className="btn primary">Save feedback</button></div>
          </form>
        </Modal>
      )}

      {/* UPLOAD CSV MODAL */}
      {modal === "csv" && (
        <Modal title="Upload estate CSV dataset" onClose={() => setModal(null)}>
          <form className="grid" style={{ gap: 12 }} onSubmit={async (e) => {
            e.preventDefault();
            if (!csvFile || !estateId) return;
            const fd = new FormData();
            fd.append("estate_id", String(estateId));
            fd.append("kind", csvKind);
            fd.append("file", csvFile);
            try {
              const r = await api<any>("/api/feature2/upload-csv", { method: "POST", body: fd });
              toast(`Uploaded ${r.rows_processed} ${r.kind} rows (${r.blocks_created} new blocks)`);
              setModal(null); await reloadEstates(); reload();
            } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Dataset type</span>
                <select className="input" value={csvKind} onChange={(e) => setCsvKind(e.target.value as any)}>
                  <option value="yields">Monthly yields (block_code, year, month, yield_t_ha)</option>
                  <option value="leaf_samples">Leaf labs (block_code, sampled_on, n_pct, p_pct, k_pct, ca_pct, mg_pct)</option>
                  <option value="treatments">Treatments (block_code, applied_on, category, product_name)</option>
                </select>
              </label>
              <label className="field"><span>CSV file</span>
                <input className="input" type="file" accept=".csv,text/csv" onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)} required />
              </label>
            </div>
            <div className="actions" style={{ justifyContent: "space-between" }}>
              <button type="button" className="btn sm" onClick={() => download(`/api/feature2/csv-template/${csvKind}`, `agrinexa_${csvKind}_template.csv`)}>
                <Download size={13} />Download sample CSV
              </button>
              <button type="submit" className="btn primary">Upload &amp; process</button>
            </div>
          </form>
        </Modal>
      )}

      {/* VERIFY PENDING FEEDBACK MODAL */}
      {modal === "verify_feedback" && (
        <Modal title={`Verify outcome · Block ${vfForm.block}`} onClose={() => setModal(null)}>
          <form className="grid" style={{ gap: 12 }} onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api(`/api/feature2/feedback/${vfForm.id}`, {
                method: "PATCH",
                json: {
                  outcome_status: vfForm.outcome_status,
                  verified_yield_t_ha: vfForm.verified_yield_t_ha ? Number(vfForm.verified_yield_t_ha) : null,
                  notes: vfForm.notes,
                },
              });
              toast("Outcome verified"); setModal(null); reload();
            } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Verified outcome</span>
                <select className="input" value={vfForm.outcome_status} onChange={(e) => setVfForm({ ...vfForm, outcome_status: e.target.value })}>
                  <option value="improved">Improved</option><option value="no_change">No change</option><option value="declined">Declined</option>
                </select>
              </label>
              <label className="field"><span>Verified yield (t/Ha)</span>
                <input className="input" type="number" step="0.01" value={vfForm.verified_yield_t_ha} onChange={(e) => setVfForm({ ...vfForm, verified_yield_t_ha: e.target.value })} />
              </label>
            </div>
            <label className="field"><span>Notes</span><input className="input" value={vfForm.notes} onChange={(e) => setVfForm({ ...vfForm, notes: e.target.value })} /></label>
            <div className="actions"><button type="submit" className="btn primary">Save outcome</button></div>
          </form>
        </Modal>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- block detail (two dropdown sections)
const NUTS: [key: string, label: string, field: "n_pct" | "p_pct" | "k_pct" | "ca_pct" | "mg_pct" | "b_ppm", d: number][] = [
  ["N", "N %", "n_pct", 2], ["P", "P %", "p_pct", 3], ["K", "K %", "k_pct", 2], ["Ca", "Ca %", "ca_pct", 2], ["Mg", "Mg %", "mg_pct", 2], ["B", "B ppm", "b_ppm", 1],
];

function Section({ title, icon, open, onToggle, testid, children }: { title: string; icon: ReactNode; open: boolean; onToggle(): void; testid: string; children: ReactNode }) {
  return (
    <div className={`m2-acc${open ? " open" : ""}`} data-testid={testid}>
      <button type="button" className="m2-acc-head" onClick={onToggle} aria-expanded={open}>
        {icon}<b>{title}</b><ChevronDown size={16} className="chev" />
      </button>
      {open && <div className="m2-acc-body">{children}</div>}
    </div>
  );
}

function BlockDetail({ row, det, unit, coverage, basis, estateId, canLeaf, onLeaf, onClose }: {
  row: BlockRow | null; det: any; unit: string; coverage: number | null; basis?: string; estateId: number | null;
  canLeaf: boolean; onLeaf(id: number): void; onClose(): void;
}) {
  const navigate = useNavigate();
  const [open, setOpen] = useState<{ yield: boolean; dris: boolean }>({ yield: false, dris: false });
  const id = row?.block_id ?? det?.block?.id;
  const code = row?.code ?? det?.block?.code ?? "";
  const leaf = row?.leaf ?? null;
  const soil = row?.soil_latest ?? null;
  const history: any[] = det?.leaf_samples ?? [];
  const annual: any[] = det?.cohort_annual ?? [];
  const monthly: any[] = det?.yields ?? [];
  return (
    <Modal title={`Block ${code}`} onClose={onClose} wide>
      <div className="grid" style={{ gap: 12 }} data-testid="m2-detail">
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn sm primary" onClick={() => navigate(`/simulator?block_id=${id}`)}><Lightbulb size={14} />Open in Solutions (M3)</button>
          <button className="btn sm" onClick={() => navigate(`/inspection?block_id=${id}&tab=queue`)}><ScanSearch size={14} />Flag for Inspection (M4)</button>
          {estateId && <Link className="btn sm ghost" to={`/pollination/observations?estate_id=${estateId}&block=${id}`}><Images size={14} />Captures (M1)</Link>}
        </div>
        <div className="small muted">
          Planting year <b>{det?.block?.planting_year ?? row?.planting_year ?? "–"}</b> · Age <b>{row?.plant_age_years != null ? `${row.plant_age_years}y` : "–"}</b> · Area <b>{det?.block?.area_ha ?? row?.area_ha ?? "–"} Ha</b>
        </div>

        <Section title="Yield & Forecast" icon={<TrendingUp size={16} />} open={open.yield} onToggle={() => setOpen((o) => ({ ...o, yield: !o.yield }))} testid="acc-yield">
          <div className="m2-facts">
            <div><span>Latest yield</span><b>{row?.latest_yield_t_ha != null ? `${fmt(row.latest_yield_t_ha, 2)} ${unit}` : "–"}</b><small>{row?.latest_year_month ?? ""}</small></div>
            <div><span>12-month avg</span><b>{row?.avg_12m_t_ha != null ? `${fmt(row.avg_12m_t_ha, 2)} ${unit}` : "–"}</b></div>
            <div><span>vs age peers</span><b style={{ color: row?.vs_peer_pct == null ? undefined : row.vs_peer_pct < 0 ? "var(--bad)" : "var(--good)" }}>
              {row?.vs_peer_pct != null ? `${row.vs_peer_pct > 0 ? "+" : ""}${row.vs_peer_pct}%` : "–"}</b></div>
            <div title={basis}><span>Next forecast{row?.forecast_target ? ` (${row.forecast_target})` : ""}</span>
              <b>{row?.forecast_next_t_ha != null ? `${fmt(row.forecast_next_t_ha, 2)} ${unit}` : "–"}</b>
              <small>{row?.forecast_next_t_ha == null ? (row?.forecast_note ?? "") : row.forecast_low != null && row.forecast_high != null
                ? `${fmt(row.forecast_low, 2)}–${fmt(row.forecast_high, 2)}${coverage != null ? ` (${Math.round(coverage * 100)}% range)` : ""}` : "Ridge model"}</small></div>
          </div>
          {!det ? <Spinner label="Loading history" /> : monthly.length > 0 ? (
            <AreaChart label="Block monthly yield" unit=" t/Ha" height={180}
              data={monthly.map((y) => ({ label: y.ym.slice(2), value: y.yield_t_ha, sub: y.plant_status ?? undefined }))} />
          ) : annual.length > 0 ? (
            <AreaChart label="Block annual yield" unit=" t/Ha/yr" height={180}
              data={annual.map((a) => ({ label: String(a.year), value: a.yield_t_ha, sub: `ABW ${a.abw_kg ?? "–"} kg · ${a.bunch_no_per_palm ?? "–"} bunches/palm` }))} />
          ) : <Empty title="No yield records for this block" />}
        </Section>

        <Section title="Leaf & DRIS Diagnostics" icon={<Leaf size={16} />} open={open.dris} onToggle={() => setOpen((o) => ({ ...o, dris: !o.dris }))} testid="acc-dris">
          {!leaf ? (
            <Empty title="No leaf lab recorded" icon={<Leaf size={22} />}>
              {canLeaf && id ? <button className="btn sm primary" style={{ marginTop: 8 }} onClick={() => onLeaf(id)}><Plus size={14} />Log leaf sample</button> : null}
            </Empty>
          ) : (<>
            <div className="small muted">Latest foliar lab: <b>{leaf.sampling_year}</b> (sampled {fmtDate(leaf.sampled_on)})</div>
            <div className="m2-nuts">
              {NUTS.map(([k, label, f, d]) => {
                const v = leaf[f]; const st = leaf.statuses[k];
                return <div key={k}><span>{label}</span><b>{v != null ? fmt(v, d) : "–"}</b>{st && <span className={`badge ${NUT_TONE[st] ?? ""}`}>{st}</span>}</div>;
              })}
            </div>
            <div className="m2-facts">
              <div><span>DRIS NBI</span><b>{fmt(leaf.dris_nbi, 1)}</b><small>lower is more balanced</small></div>
              <div><span>Most limiting</span><b>{leaf.most_limiting}</b><small>index {leaf.indices[leaf.most_limiting]}</small></div>
              <div><span>Soil pH / CEC</span><b>{soil ? `${fmt(soil.ph_h2o, 2)} / ${fmt(soil.cec, 1)}` : "–"}</b><small>{soil ? `soil lab ${soil.sampling_year}` : "No soil lab"}</small></div>
            </div>
            {canLeaf && id && <div><button className="btn sm" onClick={() => onLeaf(id)}><Plus size={14} />Log leaf sample</button></div>}
          </>)}
          {history.length > 1 && (
            <div className="table-wrap"><table className="t">
              <thead><tr><th>Year</th><th>N %</th><th>P %</th><th>K %</th><th>Mg %</th><th>NBI</th><th>Limiting</th></tr></thead>
              <tbody>{history.slice(0, 6).map((h) => (
                <tr key={h.id}><td>{h.sampling_year}</td><td className="num">{fmt(h.n_pct, 2)}</td><td className="num">{fmt(h.p_pct, 3)}</td>
                  <td className="num">{fmt(h.k_pct, 2)}</td><td className="num">{fmt(h.mg_pct, 2)}</td><td className="num">{fmt(h.dris_nbi, 1)}</td><td>{h.most_limiting}</td></tr>))}
              </tbody>
            </table></div>
          )}
          {det?.soil_samples?.some((x: any) => x.anomalies?.length) && (
            <div className="badge warn">Audit note: a soil sample has a Base Saturation &gt; 100% anomaly (kept raw, not imputed)</div>
          )}
        </Section>
      </div>
    </Modal>
  );
}
