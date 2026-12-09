import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Brain, FileJson, FileText, FlaskConical, Flower2, Info, Network, Printer, ScanSearch } from "lucide-react";
import { api } from "../api";
import { useEstate, useLoad, useToast } from "../state";
import { DataBadge, Empty, ErrorBox, Spinner, fmt, fmtDate, human } from "../ui";

// Every value below comes from /api/report/executive, which reuses the module services (no estimates here).
interface Dossier {
  estate: { id: number; name: string; region: string; country: string; data_class: string; blocks: number };
  generated_at: string; generated_by: string; open_modules: string[]; notes: string[];
  m1: {
    kpis: { observations: number; flowering_structures: number; palms_observed: number; blocks_covered: number; pending_reviews: number; reviewed_detections: number };
    census: { male_tags: number; female_tags: number; sex_ratio_female_pct?: number | null; visits: number; weevil_counts: number; mean_weevils_per_spikelet: number | null; bunch_analyses: number; mean_fruit_set_pct: number | null };
    captures_by_data_class: Record<string, number>;
    model: { name: string; metrics: Record<string, any> } | null;
  };
  m2: {
    mode: string; unit: string | null; yield_unit?: string; median_yield: number | null; median_period: string | null; years: number[] | null;
    leaf_labs: number; soil_labs: number; treatments: number; treatment_focus: { focus: string; count: number; share: number }[]; error: string | null;
    kpis?: { blocks_total: number; yield_records: number; avg_12m_yield_t_ha: number | null; forecast_ready_blocks: number; below_peer_blocks: number; nutrient_risk_blocks: number; feedback_total: number; feedback_verified: number };
    model?: { name: string; metrics: Record<string, any> } | null;
    forecast?: { blocks: number; target: string | null; mean_t_ha: number | null };
    forecast_interval?: { coverage: number | null; basis: string } | null;
    below_peer?: { block_id: number; code: string; vs_peer_pct: number; avg_12m_t_ha: number | null }[]; below_peer_total?: number;
    limiting_nutrients?: { nutrient: string; blocks: number; low: number }[];
  };
  m3: { saved: number; recent: { id: number; name: string; created_at: string; scope: string; block: string | null; unit: string; periods: string[];
    baseline_t_ha: number; harvest_adjusted_t_ha: number; delta_t_ha: number; delta_ffb_t: number | null; model_name: string }[] };
  m4: { open_reports: number; active_inspections: number; verified_inspections: number; hit_rate: number | null; hit_rate_n: number; error: string | null;
    bands?: Record<string, number>; top?: { block_id: number; code: string; band: string; score: number; reasons: string[] }[];
    hit_rate_detail: { note: string } };
  m5: { pooling: { compatible: boolean; reason?: string }; edge_nodes: number; node_status: Record<string, number>; nodes_with_model: number;
    fed_rounds: number; last_round: { round_name: string; status: string; created_at: string; total_samples: number; max_diff_vs_pooled: number | null } | null;
    network_real_estates: number } | null;
}

const poolShort = (r?: string) => (!r ? "–" : r.startsWith("annual") ? "Annual schema" : r.startsWith("no monthly") ? "No yield data"
  : r.includes("excluded") ? "Excluded" : r.startsWith("only") ? "Too few months" : r);
const pct = (v: number | null | undefined, d = 0) => (v == null ? "–" : `${fmt(v * 100, d)}%`);

function Sec({ n, icon, title, to, children }: { n: number; icon: ReactNode; title: string; to: string; children: ReactNode }) {
  return (
    <section className="dossier-sec">
      <div className="dossier-h"><span className="dossier-n">M{n}</span>{icon}<h3>{title}</h3>
        <Link to={to} className="small no-print" style={{ marginLeft: "auto" }}>Open module →</Link></div>
      {children}
    </section>
  );
}
function Facts({ items }: { items: [string, ReactNode][] }) {
  return <div className="grid g-4" style={{ gap: 10 }}>{items.map(([k, v]) => <div key={k} className="wx-stat"><span>{k}</span><b className="num">{v}</b></div>)}</div>;
}

export default function ExecutiveReport() {
  const { estateId } = useEstate();
  const toast = useToast();
  const { data: d, error } = useLoad(() => (estateId ? api<Dossier>(`/api/report/executive?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  if (!estateId) return <Empty title="No estate selected">Add an estate in Settings first.</Empty>;
  if (error) return <ErrorBox msg={error} />;
  if (!d || d.estate.id !== estateId) return <Spinner />;

  const exportJson = () => {
    try {
      const url = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }));
      const a = document.createElement("a"); a.href = url; a.download = `agrinexa_dossier_${d.estate.name.replace(/\s+/g, "_")}_${d.generated_at.slice(0, 10)}.json`;
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e: any) { toast(e.message, true); }
  };
  const { m1, m2, m3, m4, m5 } = d;
  const unit = m2.yield_unit ?? m2.unit ?? "";
  const m2metric = m2.model?.metrics ?? {};

  return (
    <div className="grid report" style={{ gap: 18 }}>
      <div className="no-print page-head" style={{ marginBottom: 0 }}>
        <div><div className="eyebrow"><FileText size={14} />All modules</div><h1>Executive estate dossier</h1></div>
        <div className="actions">
          <button className="btn" onClick={exportJson}><FileJson size={15} />Export JSON summary</button>
          <button className="btn primary" onClick={() => window.print()}><Printer size={15} />Print / Save PDF</button>
        </div>
      </div>

      <section className="card card-pad report-sheet" data-testid="dossier">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 16, flexWrap: "wrap", borderBottom: "2px solid var(--brand)", paddingBottom: 14 }}>
          <div><div className="eyebrow" style={{ marginBottom: 2 }}>AgriNexa · Executive estate dossier</div>
            <h1 style={{ fontSize: 24 }}>{d.estate.name} <DataBadge c={d.estate.data_class} /></h1>
            <div className="muted small">Generated {fmtDate(d.generated_at)} by {d.generated_by} · {fmt(d.estate.blocks)} blocks · modules with data: {d.open_modules.map((m) => m.toUpperCase()).join(", ") || "none"}</div></div>
          <div className="muted small" style={{ textAlign: "right", maxWidth: 320 }}>Values are recorded data or outputs of the evaluated models. Missing values show “–”; nothing is estimated for this report.</div>
        </div>

        <Sec n={1} icon={<Flower2 size={16} />} title="Pollination Intelligence" to="/pollination">
          <Facts items={[["Captures analysed", fmt(m1.kpis.observations)], ["Inflorescences detected", fmt(m1.kpis.flowering_structures)],
            ["Tagged (male / female)", `${fmt(m1.census.male_tags)} / ${fmt(m1.census.female_tags)}${m1.census.sex_ratio_female_pct != null ? ` (${fmt(m1.census.sex_ratio_female_pct, 1)}% F)` : ""}`], ["Mean fruit set", m1.census.mean_fruit_set_pct == null ? "–" : `${fmt(m1.census.mean_fruit_set_pct, 1)}%`]]} />
          <p className="small" style={{ margin: "8px 0 0" }}>
            {fmt(m1.kpis.palms_observed)} palms in {fmt(m1.kpis.blocks_covered)} blocks · {fmt(m1.census.visits)} census visits · {fmt(m1.census.bunch_analyses)} bunch analyses
            · {fmt(m1.kpis.pending_reviews)} detections awaiting expert review.
            {m1.model && <> Detector <b>{m1.model.name}</b>: box AP50 {fmt(m1.model.metrics.box_ap50, 2)}, image presence F1 {fmt(m1.model.metrics.image_presence_f1, 2)}, tree-count MAE {fmt(m1.model.metrics.tree_count_mae, 2)} ({m1.model.metrics.source ?? "held-out test"}).</>}
          </p>
          {Object.keys(m1.captures_by_data_class).length > 0 && <p className="small muted" style={{ margin: "4px 0 0" }}>Captures by data class: {Object.entries(m1.captures_by_data_class).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>}
        </Sec>

        <Sec n={2} icon={<Brain size={16} />} title="Self-Learning Intelligence" to="/learning">
          {m2.error ? <div className="notice amber"><Info size={16} /><div>{m2.error}</div></div> : <>
            <Facts items={[[`Median yield ${m2.median_period ? `(${m2.median_period})` : ""}`, m2.median_yield == null ? "–" : `${fmt(m2.median_yield, 2)} ${unit}`],
              [`Next forecast${m2.forecast?.target ? ` (${m2.forecast.target})` : ""}`, m2.forecast?.mean_t_ha == null ? "–" : `${fmt(m2.forecast.mean_t_ha, 2)} ${unit}`],
              ["Blocks >10% below age peers", m2.below_peer_total == null ? "–" : `${fmt(m2.below_peer_total)} of ${fmt(m2.kpis?.blocks_total)}`],
              ["Leaf / soil labs · treatments", `${fmt(m2.leaf_labs)} / ${fmt(m2.soil_labs)} · ${fmt(m2.treatments)}`]]} />
            <div className="grid g-2" style={{ gap: 14, marginTop: 10 }}>
              <div>
                <div className="small strong" style={{ marginBottom: 4 }}>Furthest below age peers</div>
                {!m2.below_peer?.length ? <div className="small muted">No block is more than 10% below its age peers.</div> :
                  <div className="table-wrap"><table className="t"><thead><tr><th>Block</th><th>vs peer</th><th>12m avg</th></tr></thead>
                    <tbody>{m2.below_peer.map((b) => <tr key={b.block_id}><td className="strong">{b.code}</td><td className="num">{b.vs_peer_pct}%</td><td className="num">{fmt(b.avg_12m_t_ha, 2)}</td></tr>)}</tbody></table></div>}
              </div>
              <div>
                <div className="small strong" style={{ marginBottom: 4 }}>Top limiting nutrients (DRIS, latest leaf lab per block)</div>
                {!m2.limiting_nutrients?.length ? <div className="small muted">No leaf DRIS labs for this estate.</div> :
                  <div className="table-wrap"><table className="t"><thead><tr><th>Nutrient</th><th>Most limiting in</th><th>Rated low</th></tr></thead>
                    <tbody>{m2.limiting_nutrients.slice(0, 5).map((x) => <tr key={x.nutrient}><td className="strong">{x.nutrient}</td><td className="num">{x.blocks} blocks</td><td className="num">{x.low}</td></tr>)}</tbody></table></div>}
              </div>
            </div>
            {m2.model && <p className="small muted" style={{ margin: "8px 0 0" }}>Model <b>{m2.model.name}</b>: test MAE {fmt(m2metric.test_mae, 3)} {unit}{m2metric.test_r2 != null ? `, R² ${fmt(m2metric.test_r2, 2)}` : ""}{m2metric.source ? ` (${m2metric.source})` : ""}{m2.forecast_interval?.coverage != null ? ` · interval coverage ${pct(m2.forecast_interval.coverage)}` : ""}.</p>}
          </>}
        </Sec>

        <Sec n={3} icon={<FlaskConical size={16} />} title="Scenario Simulator" to="/simulator">
          {!m3.saved ? <div className="small muted">No saved what-if scenarios for this estate yet.</div> :
            <div className="table-wrap"><table className="t"><thead><tr><th>Scenario</th><th>Scope</th><th>Baseline (horizon total)</th><th>Scenario</th><th>Change</th><th>Saved</th></tr></thead>
              <tbody>{m3.recent.map((s) => <tr key={s.id}><td className="strong">{s.name}</td><td>{s.block ?? human(s.scope)}</td>
                <td className="num">{fmt(s.baseline_t_ha, 2)} <span className="small muted">t/Ha over {s.periods?.length ?? "–"} {s.unit?.endsWith("/yr") ? "yr" : "mo"}</span></td><td className="num">{fmt(s.harvest_adjusted_t_ha, 2)}</td>
                <td className="num">{s.delta_t_ha > 0 ? "+" : ""}{fmt(s.delta_t_ha, 2)}{s.delta_ffb_t != null ? ` (${s.delta_ffb_t > 0 ? "+" : ""}${fmt(s.delta_ffb_t, 1)} t FFB)` : ""}</td>
                <td>{fmtDate(s.created_at)}</td></tr>)}</tbody></table></div>}
          {m3.saved > m3.recent.length && <p className="small muted">Showing the latest {m3.recent.length} of {m3.saved}.</p>}
        </Sec>

        <Sec n={4} icon={<ScanSearch size={16} />} title="Inspection Agent" to="/inspection">
          <Facts items={[["High / medium priority blocks", m4.bands ? `${fmt(m4.bands.high ?? 0)} / ${fmt(m4.bands.medium ?? 0)}` : "–"], ["Open field reports", fmt(m4.open_reports)],
            ["Active inspections", fmt(m4.active_inspections)], ["Issue confirmed (hit rate)", m4.hit_rate == null ? "–" : `${pct(m4.hit_rate)} of ${m4.hit_rate_n}`]]} />
          {m4.error && <div className="notice amber" style={{ marginTop: 8 }}><Info size={16} /><div>{m4.error}</div></div>}
          {!!m4.top?.length && <div className="table-wrap" style={{ marginTop: 10 }}><table className="t"><thead><tr><th>Block</th><th>Priority</th><th>Evidence</th></tr></thead>
            <tbody>{m4.top.map((b) => <tr key={b.block_id}><td className="strong">{b.code}</td><td>{human(b.band)} · {fmt(b.score)}</td><td className="small">{b.reasons.join(" · ")}</td></tr>)}</tbody></table></div>}
          <p className="small muted" style={{ margin: "6px 0 0" }}>{fmt(m4.verified_inspections)} verified inspections (two-person rule). {m4.hit_rate_detail.note}</p>
        </Sec>

        {m5 && <Sec n={5} icon={<Network size={16} />} title="Plantation Network & Edge" to="/network">
          <Facts items={[["FedRidge pooling", m5.pooling.compatible ? "Pool-ready" : poolShort(m5.pooling.reason)], ["Federated rounds incl. this estate", fmt(m5.fed_rounds)],
            ["Edge nodes registered", fmt(m5.edge_nodes)], ["Nodes with a model assigned", fmt(m5.nodes_with_model)]]} />
          <p className="small" style={{ margin: "8px 0 0" }}>
            Network: {fmt(m5.network_real_estates)} real estates.{!m5.pooling.compatible && m5.pooling.reason ? ` Pooling: ${m5.pooling.reason}.` : ""}
            {Object.keys(m5.node_status).length > 0 && <> Node status: {Object.entries(m5.node_status).map(([k, v]) => `${human(k)} ${v}`).join(" · ")}.</>}
            {m5.last_round && <> Last round <b>{m5.last_round.round_name}</b> ({human(m5.last_round.status)}, {fmt(m5.last_round.total_samples)} samples, {fmtDate(m5.last_round.created_at)}).</>}
          </p>
        </Sec>}

        {d.notes.length > 0 && <section className="dossier-sec"><div className="dossier-h"><Info size={16} /><h3>Data notes</h3></div>
          <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{d.notes.map((n) => <li key={n}>{n}</li>)}</ul></section>}
      </section>
    </div>
  );
}
