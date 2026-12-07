import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  Activity, AlertTriangle, Brain, CheckCircle2, Cpu, Database, Download, FlaskConical, Images, Leaf, Plus, RefreshCw, ScanSearch, Search, SlidersHorizontal, TrendingUp, Upload,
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
  f1_pollination: { f1_captures: number; f1_flowers_per_capture: number | null; weevils_per_spikelet: number | null; fruit_set_pct: number | null };
  signal_status: "attention" | "balanced" | "no_data"; signal_label: string;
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

type TabKey = "overview" | "dris" | "actions" | "models";
type ModalKind = null | "yield" | "leaf" | "treatment" | "feedback" | "verify_feedback" | "csv";

const NUT_TONE: Record<string, string> = { optimal: "good", low: "bad", high: "warn", missing: "outline" };
const OUTCOME_TONE: Record<string, string> = { improved: "good", pending: "info", no_change: "warn", declined: "bad" };

export default function LearningDashboard() {
  const { estates, estate, estateId, setEstateId, reload: reloadEstates } = useEstate();
  const { can } = useAuth();
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const navigate = useNavigate();
  const linkBlock = useDeepLinkBlock();
  const [tab, setTab] = useState<TabKey>(() => (sp.get("tab") === "treatments" ? "actions" : ((sp.get("tab") as TabKey) || "overview")));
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
  const [onlyAttention, setOnlyAttention] = useState(false);
  const [showEmpty, setShowEmpty] = useState(false);
  const emptyBlocks = (data?.blocks ?? []).filter((b) => b.signal_status === "no_data").length;

  const visibleBlocks = (data?.blocks ?? []).filter((b) => {
    if (onlyAttention && b.signal_status !== "attention") return false;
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
      if (can("field", "agronomist", "admin")) { setTForm((f) => ({ ...f, block_id: linkBlock })); setModal("treatment"); }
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
        eyebrow={<><Brain size={14} />Module 2</>}
        title="Self-Learning Intelligence"
        sub={<>{estate?.name ?? "Select an estate"} {estate && <DataBadge c={estate.data_class} />}</>}
        actions={
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {can("agronomist", "admin") && (
              <>
                <button className="btn sm" disabled={busyImport} onClick={() => openModal("csv")}><Upload size={14} />Upload CSV</button>
                {!estates.some((e) => e.name === "Estate 2") && (
                  <button className="btn sm" disabled={busyImport} onClick={() => importEstateSource("/api/feature2/import-phc-yaligimba", (r) => `Imported ${r.estate_name}: ${r.annual_records_added} cohort-years, ${r.treatments_added} fert logs`)}><Database size={14} />Import Estate 2 (Annual)</button>)}
              </>
            )}
            {can("field", "agronomist", "admin") && blocks.length > 0 && (
              <>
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
          ["overview", "Yield & Forecasts", TrendingUp],
          ["dris", "Leaf & DRIS Diagnostics", Leaf],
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
                {can("admin", "agronomist") && (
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
          <Kpi icon={<AlertTriangle size={20} />} label="Attention blocks"
            value={data.blocks.filter((b) => b.signal_status === "attention").length}
            hint={`${data.kpis.nutrient_risk_blocks} nutrient risk · ${data.kpis.below_peer_blocks} below peer`}
            tone={data.blocks.some((b) => b.signal_status === "attention") ? "amber" : ""} />
          <Kpi icon={<Activity size={20} />} label="Treatments & feedback"
            value={`${data.kpis.treatments_logged} / ${data.kpis.feedback_verified}`}
            hint={`${data.kpis.leaf_samples} leaf labs · ${data.kpis.feedback_total} total feedback`} />
        </div>

        {/* TAB 1: YIELD & FORECASTS */}
        {tab === "overview" && (
          <>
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

            <Card
              title="Block yield, peer benchmark & next-period forecast"
              sub={`${visibleBlocks.length} of ${data.blocks.length} blocks · click row for history`}
              right={
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                  <div style={{ position: "relative" }}>
                    <Search size={14} style={{ position: "absolute", left: 9, top: "50%", transform: "translateY(-50%)", opacity: 0.5 }} />
                    <input className="input" style={{ paddingLeft: 28, width: 150, height: 30, fontSize: 12.5 }}
                      placeholder="Filter block…" value={blockQuery} onChange={(e) => setBlockQuery(e.target.value)} />
                  </div>
                  <button className={`btn sm ${onlyAttention ? "primary" : ""}`} onClick={() => setOnlyAttention((v) => !v)}>
                    <AlertTriangle size={13} />Attention only
                  </button>
                  {emptyBlocks > 0 && (
                    <button className={`btn sm ${showEmpty ? "primary" : ""}`} onClick={() => setShowEmpty((v) => !v)}
                      title="Blocks with no yield, leaf-lab or pollination evidence (they may have treatment or soil logs)">
                      {showEmpty ? "Hide" : "Show"} {emptyBlocks} without yield / leaf data
                    </button>
                  )}
                  {estateId && (
                    <button className="btn sm" onClick={() => download(`/api/feature2/export.csv?estate_id=${estateId}`, `agrinexa_module2_estate_${estateId}.csv`)}>
                      <Download size={13} />Export CSV
                    </button>
                  )}
                </div>
              }
              pad={false}
            >
              {!visibleBlocks.length ? <Empty title={!data.blocks.length ? "No blocks in estate" : emptyBlocks === data.blocks.length && !showEmpty ? `None of the ${data.blocks.length} blocks has yield or leaf data yet` : "No blocks match your filter"} /> : (
                <div className="table-wrap"><table className="t">
                  <thead>
                    <tr>
                      <th>Block</th><th>Age</th><th>Latest Yield</th><th>12m Avg</th>
                      <th>vs Age Peer</th><th title={data.forecast_interval?.basis ?? undefined}>Next Forecast</th><th>DRIS Limiting</th>
                      <th>Pollination</th><th>Signal</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleBlocks.map((b) => (
                      <tr key={b.block_id} style={{ cursor: "pointer" }} onClick={() => setDetailBlockId(b.block_id)}>
                        <td className="strong">{b.code}</td>
                        <td className="num">{b.plant_age_years != null ? `${b.plant_age_years}y` : "–"}</td>
                        <td className="num">
                          {b.latest_yield_t_ha != null ? `${fmt(b.latest_yield_t_ha, 2)}` : "–"}
                          {b.latest_year_month && <div className="small muted">{b.latest_year_month}</div>}
                        </td>
                        <td className="num strong">{b.avg_12m_t_ha != null ? `${fmt(b.avg_12m_t_ha, 2)}` : "–"}</td>
                        <td className="num">
                          {b.vs_peer_pct != null ? (
                            <span className={`badge ${b.vs_peer_pct < -10 ? "bad" : b.vs_peer_pct > 10 ? "good" : "outline"}`}>
                              {b.vs_peer_pct > 0 ? "+" : ""}{b.vs_peer_pct}%
                            </span>
                          ) : "–"}
                        </td>
                        <td className="num">
                          {b.forecast_next_t_ha != null ? (
                            <span title={data.forecast_interval?.basis}>
                              <b>{fmt(b.forecast_next_t_ha, 2)}</b>
                              {b.forecast_low != null && b.forecast_high != null && (
                                <div className="small">{fmt(b.forecast_low, 2)}–{fmt(b.forecast_high, 2)}
                                  {data.forecast_interval?.coverage != null ? ` (${Math.round(data.forecast_interval.coverage * 100)}%)` : ""}</div>)}
                              <div className="small muted">{b.forecast_target}</div>
                            </span>
                          ) : <span className="small muted">{b.forecast_note ?? "–"}</span>}
                        </td>
                        <td>
                          {b.leaf ? (
                            <>
                              <span className={`badge ${b.leaf.statuses[b.leaf.most_limiting] === "low" ? "bad" : "info"}`}>
                                {b.leaf.most_limiting} ({b.leaf.indices[b.leaf.most_limiting]})
                              </span>
                              <div className="small muted">NBI {b.leaf.dris_nbi} ({b.leaf.sampling_year})</div>
                            </>
                          ) : b.cohort_extra ? (
                            <div className="small">
                              <div>Fert {b.cohort_extra.fert_kg_palm ?? "–"} kg/p · WD {b.cohort_extra.water_deficit_mm ?? "–"} mm</div>
                              <div className="muted">ABW {b.cohort_extra.abw_kg ?? "–"} kg · {b.cohort_extra.bunch_no ?? "–"} b/palm</div>
                            </div>
                          ) : b.soil_latest ? (
                            <div className="small">
                              <div>Soil pH {fmt(b.soil_latest.ph_h2o, 2)} · CEC {fmt(b.soil_latest.cec, 1)}</div>
                              <div className="muted">{b.treatments_count} fert apps</div>
                            </div>
                          ) : <span className="muted small">No leaf lab</span>}
                        </td>
                        <td className="small">
                          {b.f1_pollination.f1_captures > 0 || b.f1_pollination.fruit_set_pct != null ? (
                            <>
                              <div>{b.f1_pollination.f1_flowers_per_capture != null ? `${b.f1_pollination.f1_flowers_per_capture} fl/cap` : `${b.f1_pollination.f1_captures} cap`}</div>
                              <div className="muted">
                                {b.f1_pollination.weevils_per_spikelet != null ? `${b.f1_pollination.weevils_per_spikelet} wv/sp · ` : ""}
                                {b.f1_pollination.fruit_set_pct != null ? `${b.f1_pollination.fruit_set_pct}% FS` : ""}
                              </div>
                            </>
                          ) : <span className="muted">No F1 data</span>}
                          <Link to={`/pollination/observations?estate_id=${estateId}&block=${b.block_id}`} className="small"
                            onClick={(e) => e.stopPropagation()} title={`Pollination captures for ${b.code}`}
                            style={{ display: "inline-flex", alignItems: "center", gap: 4, marginTop: 2 }}>
                            <Images size={12} />Captures</Link>
                        </td>
                        <td>
                          <span className={`badge ${b.signal_status === "attention" ? "warn" : b.signal_status === "balanced" ? "good" : "outline"}`}>
                            {b.signal_label}
                          </span>
                          <div className="small" style={{ display: "flex", gap: 8, marginTop: 4 }} onClick={(e) => e.stopPropagation()}>
                            <Link to={`/simulator?block_id=${b.block_id}`} title={`Simulate ${b.code} in Module 3`}>M3</Link>
                            <Link to={`/inspection?block_id=${b.block_id}&tab=queue`} title={`Flag ${b.code} for inspection (Module 4)`}>M4</Link>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </Card>
          </>
        )}

        {/* TAB 2: LEAF & DRIS */}
        {tab === "dris" && (
          <Card
            title="Leaf foliar concentrations & Beaufils DRIS balance"
            sub={`${data.blocks.filter((b) => b.leaf).length} blocks with lab events`}
            icon={<Leaf size={16} />}
            right={can("agronomist", "admin") && blocks.length > 0 && (
              <button className="btn primary sm" onClick={() => openModal("leaf")}><Plus size={14} />Log leaf sample</button>
            )}
            pad={false}
          >
            <div className="table-wrap"><table className="t">
              <thead>
                <tr><th>Block</th><th>Year</th><th>N %</th><th>P %</th><th>K %</th><th>Ca %</th><th>Mg %</th><th>B ppm</th><th>DRIS NBI</th><th>Most Limiting</th><th>Soil pH / CEC</th></tr>
              </thead>
              <tbody>
                {data.blocks.map((b) => (
                  <tr key={b.block_id}>
                    <td className="strong">{b.code}</td>
                    <td>{b.leaf?.sampling_year ?? b.soil_latest?.sampling_year ?? "–"}</td>
                    {b.leaf ? (
                      <>
                        <td><span className={`badge ${NUT_TONE[b.leaf.statuses.N]}`}>{fmt(b.leaf.n_pct, 2)}</span></td>
                        <td><span className={`badge ${NUT_TONE[b.leaf.statuses.P]}`}>{fmt(b.leaf.p_pct, 3)}</span></td>
                        <td><span className={`badge ${NUT_TONE[b.leaf.statuses.K]}`}>{fmt(b.leaf.k_pct, 2)}</span></td>
                        <td><span className={`badge ${NUT_TONE[b.leaf.statuses.Ca]}`}>{fmt(b.leaf.ca_pct, 2)}</span></td>
                        <td><span className={`badge ${NUT_TONE[b.leaf.statuses.Mg]}`}>{fmt(b.leaf.mg_pct, 2)}</span></td>
                        <td>{b.leaf.b_ppm != null ? fmt(b.leaf.b_ppm, 1) : "–"}</td>
                        <td className="num strong">{b.leaf.dris_nbi}</td>
                        <td><span className="badge warn">{b.leaf.most_limiting} ({b.leaf.indices[b.leaf.most_limiting]})</span></td>
                      </>
                    ) : <td colSpan={8} className="muted small">No leaf sample recorded</td>}
                    <td className="small num">
                      {b.soil_latest ? `pH ${fmt(b.soil_latest.ph_h2o, 2)} · CEC ${fmt(b.soil_latest.cec, 1)}` : "–"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </Card>
        )}

        {/* TAB 3: TREATMENTS & FEEDBACK */}
        {tab === "actions" && (
          <div className="grid g-2" style={{ gap: 20 }}>
            <Card
              title="Fertiliser & biological treatment log"
              sub={`${data.recent_treatments.length} recent`}
              right={can("field", "agronomist", "admin") && blocks.length > 0 && (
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
              right={can("field", "agronomist", "admin") && blocks.length > 0 && (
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
                          {can("field", "agronomist", "admin") && fb.outcome_status === "pending" && (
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

      {/* BLOCK DETAIL MODAL */}
      {detailBlockId && blockDet && (
        <Modal title={`Block ${blockDet.block.code} · History & Lab`} onClose={() => setDetailBlockId(null)}>
          <div className="grid" style={{ gap: 14 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button className="btn sm primary" onClick={() => navigate(`/simulator?block_id=${detailBlockId}`)}><SlidersHorizontal size={14} />Simulate in M3</button>
              <button className="btn sm" onClick={() => navigate(`/inspection?block_id=${detailBlockId}&tab=queue`)}><ScanSearch size={14} />Flag for Inspection (M4)</button>
            </div>
            <div className="small muted">
              Planting year: <b>{blockDet.block.planting_year ?? "–"}</b> · Area: <b>{blockDet.block.area_ha ?? "–"} Ha</b> · Soil lab records: <b>{blockDet.soil_samples.length}</b>
            </div>
            {blockDet.yields.length > 0 && (
              <AreaChart
                label="Block monthly yields"
                unit=" t/Ha"
                height={180}
                data={blockDet.yields.map((y: any) => ({ label: y.ym.slice(2), value: y.yield_t_ha, sub: `${y.plant_status}` }))}
              />
            )}
            {blockDet.cohort_annual?.length > 0 && (
              <BarChart
                label="Cohort annual yields"
                unit=" t/Ha/yr"
                height={180}
                data={blockDet.cohort_annual.map((a: any) => ({
                  label: String(a.year),
                  value: a.yield_t_ha,
                  sub: `ABW ${a.abw_kg}kg · ${a.bunch_no_per_palm} bunches · Fert ${a.fert_kg_per_palm}kg/p`,
                }))}
              />
            )}
            {blockDet.soil_samples.some((s: any) => s.anomalies?.length) && (
              <div className="badge warn">Audit note: soil sample flags Base Saturation &gt; 100% anomaly (kept raw, not imputed)</div>
            )}
            {blockDet.leaf_samples.length > 0 && (
              <div className="small">
                <b>Latest leaf DRIS ({blockDet.leaf_samples[0].sampling_year}):</b> N={fmt(blockDet.leaf_samples[0].n_pct, 2)}%, P={fmt(blockDet.leaf_samples[0].p_pct, 3)}%, K={fmt(blockDet.leaf_samples[0].k_pct, 2)}%, Mg={fmt(blockDet.leaf_samples[0].mg_pct, 2)}% · Limiting: <b>{blockDet.leaf_samples[0].most_limiting}</b> (NBI {blockDet.leaf_samples[0].dris_nbi})
              </div>
            )}
          </div>
        </Modal>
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
