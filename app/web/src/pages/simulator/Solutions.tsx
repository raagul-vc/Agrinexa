import { useState, type FormEvent } from "react";
import { AlertTriangle, ClipboardPlus, Droplets, Flower2, Info, Leaf, Lightbulb } from "lucide-react";
import { api, TEAM_LABEL, TEAM_SHORT, type Team } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, Empty, ErrorBox, Modal, Spinner } from "../../ui";
import { WorkerPicker } from "../../WorkerPicker";

type Group = "pollination" | "nutrition" | "water" | "health";
interface Deficit { code: string; module: string; group: Group; group_label: string; label: string; value: number | string | null; source: string }
interface Item { nutrient: string; name: string; product: string; dose_kg_per_palm_range: string; how: string }
interface Solution {
  code: string; team: Team; team_label: string; title: string; module: string; detail: string; steps: string[];
  deficit_codes: string[]; executed_as?: string; nutrient_focus?: string; items?: Item[]; dose_is_indicative?: boolean;
}
interface BlockSol { block_id: number; code: string; deficits: Deficit[]; solutions: Solution[]; groups: Group[] }
interface SolRes {
  estate: { id: number; name: string; data_class: string }; rules: Record<string, number>;
  rain: { mean_mm_month: number; months: string[]; latest_mm: number; latest_ym: string } | null;
  humidity: { rh_mean_pct: number | null } | null; analytics_error: string | null; blocks: BlockSol[];
  summary: { blocks: number; blocks_with_deficits: number; by_team: Record<string, number> };
}

const TEAM_ICON: Record<string, typeof Leaf> = { pollination: Flower2, nutrition: Leaf, field_health: Droplets };
const GROUP_TONE: Record<Group, string> = { pollination: "info", nutrition: "warn", water: "brand", health: "bad" };
const today = () => new Date().toISOString().slice(0, 10);

/** Module 3: per block, every detected problem + at most ONE bundled solution per worker team, assigned in one click (Module 4). */
export default function Solutions({ estateId, focusBlock }: { estateId: number; focusBlock?: number | null }) {
  const { can } = useAuth();
  const { data, error, loading } = useLoad(() => api<SolRes>(`/api/feature3/solutions?estate_id=${estateId}`), [estateId]);
  const [assign, setAssign] = useState<{ b: BlockSol; s: Solution } | null>(null);
  const [showAll, setShowAll] = useState(false);
  if (error) return <ErrorBox msg={error} />;
  if (loading || !data) return <Card title="Block solutions" icon={<Lightbulb size={16} />}><Spinner /></Card>;
  const withDef = data.blocks.filter((b) => b.deficits.some((d) => d.code !== "no_recent_capture"));
  const captureOnly = data.blocks.filter((b) => b.deficits.length && !withDef.includes(b));
  let list = showAll ? data.blocks.filter((b) => b.deficits.length) : withDef.slice(0, 8);
  if (focusBlock) list = [...data.blocks.filter((b) => b.block_id === focusBlock), ...list.filter((b) => b.block_id !== focusBlock)];
  const manager = can("admin", "manager");
  const r = data.rules;
  return (
    <Card title="Block solutions" sub={`${data.summary.blocks_with_deficits} of ${data.summary.blocks} blocks have an active deficit`} icon={<Lightbulb size={16} />}>
      <div className="grid" style={{ gap: 14 }} data-testid="solutions">
        <div className="notice"><Info size={16} /><div className="small">
          One plan per worker team for each block, from measured Module 1 (flowers, female / male ratio, fruit set, captures), Module 2
          (leaf DRIS, soil pH, rainfall, yield vs peers) and open Module 4 field reports. Rules: female ratio &gt; {r.female_ratio_high_pct}% or
          &lt; {r.female_ratio_low_pct}%, fruit set &lt; {r.fruit_set_low_pct}%, rain &lt; {r.rain_low_mm_month} or &gt; {r.rain_high_mm_month} mm/month
          (with humidity ≥ {r.rh_high_pct}%), soil pH &lt; {r.soil_ph_low}, DRIS NBI ≥ {r.dris_nbi_high}, yield &lt; {r.below_peer_pct}% vs peers.
          Fertiliser doses are indicative; the agronomist confirms them.
          {data.rain && <> Estate rain: <b>{data.rain.mean_mm_month} mm/month</b> (last 3 months), <b>{data.rain.latest_mm} mm</b> in {data.rain.latest_ym}.</>}
          {data.humidity?.rh_mean_pct != null && <> Humidity, last 7 days: <b>{data.humidity.rh_mean_pct}%</b>.</>}
        </div></div>
        {data.analytics_error && <div className="notice amber"><AlertTriangle size={16} /><div className="small">Module 2 data unavailable ({data.analytics_error}); only Module 1 rules were applied.</div></div>}
        {!list.length ? <Empty title="No deficits found">{captureOnly.length ? `${captureOnly.length} blocks only need a fresh capture.` : "Every block is within the rules."}</Empty> :
          <div className="grid g-2" style={{ gap: 12 }}>
            {list.map((b) => (
              <section key={b.block_id} className="card card-pad" style={{ display: "grid", gap: 10, alignContent: "start", borderColor: b.block_id === focusBlock ? "var(--brand)" : undefined }} data-testid="solution-block">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 8 }}>
                  <b style={{ fontSize: 16 }}>Block {b.code}</b>
                  <span className="small muted">{b.deficits.length} problem{b.deficits.length === 1 ? "" : "s"} · {b.solutions.length} team{b.solutions.length === 1 ? "" : "s"}</span>
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }} data-testid="problem-pills">
                  {b.deficits.map((d) => <span key={d.code} className={`badge ${GROUP_TONE[d.group] ?? ""}`} title={`${d.group_label} · ${d.source}`}>{d.label}</span>)}
                </div>
                {b.solutions.map((s) => { const I = TEAM_ICON[s.team] ?? Lightbulb; return (
                  <div key={s.team} style={{ display: "grid", gap: 6, borderTop: "1px solid var(--line)", paddingTop: 10 }} data-testid="team-solution">
                    <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}><I size={16} /><b>{s.title}</b>
                      <span className="badge outline">{s.team_label}</span></span>
                    {s.items?.length ? <ul className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 2 }}>
                      {s.items.map((it) => <li key={it.nutrient}><b>{it.name}</b>: {it.product}, {it.dose_kg_per_palm_range} kg/palm{it.nutrient === "pH" ? "" : "/yr"} – {it.how}</li>)}</ul>
                      : <ul className="small muted" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 2 }}>{s.steps.map((x, i) => <li key={i}>{x}</li>)}</ul>}
                    {manager && <div><button className="btn sm primary" onClick={() => setAssign({ b, s })} data-testid="assign-solution">
                      <ClipboardPlus size={14} />Assign {TEAM_SHORT[s.team]} team (M4)</button></div>}
                  </div>); })}
              </section>))}
          </div>}
        {(withDef.length > 8 || captureOnly.length > 0) && <button className="btn sm ghost" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Show top blocks only" : `Show all ${data.blocks.filter((b) => b.deficits.length).length} blocks with deficits`}</button>}
      </div>
      {assign && <AssignModal estateId={estateId} b={assign.b} s={assign.s} onClose={() => setAssign(null)} />}
    </Card>
  );
}

function AssignModal({ estateId, b, s, onClose }: { estateId: number; b: BlockSol; s: Solution; onClose(): void }) {
  const toast = useToast();
  const detail = `${s.title}: ${s.detail}${s.code === "fertiliser" && s.nutrient_focus ? ` (nutrients: ${s.nutrient_focus})` : ""}`.slice(0, 2000);
  const mine = b.deficits.filter((d) => s.deficit_codes.includes(d.code));
  const [f, setF] = useState({ assigned_to: 0, due_on: "", instructions: mine.map((d) => d.label).join("; ").slice(0, 2000) });
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true);
    try {
      const t = await api<{ id: number }>("/api/feature4/tasks", { method: "POST", json: { estate_id: estateId, block_id: b.block_id,
        assigned_to: f.assigned_to, due_on: f.due_on || null, instructions: f.instructions, solution_code: s.code, solution_detail: detail, team: s.team } });
      toast(`Task #${t.id} assigned to the ${TEAM_LABEL[s.team]} for block ${b.code}`); onClose();
    } catch (err: any) { toast(err.message, true); } finally { setBusy(false); }
  };
  return (
    <Modal title={`Assign ${TEAM_LABEL[s.team]} · Block ${b.code}`} onClose={onClose}>
      <form onSubmit={submit} className="grid" style={{ gap: 12 }}>
        <div className="notice"><Lightbulb size={16} /><div className="small"><b>{s.title}</b><ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{s.steps.map((x, i) => <li key={i}>{x}</li>)}</ul></div></div>
        <div className="form-grid">
          <WorkerPicker estateId={estateId} team={s.team} value={f.assigned_to} onChange={(id) => setF({ ...f, assigned_to: id })} />
          <label className="field"><span>Due date</span><input className="input" type="date" min={today()} value={f.due_on} onChange={(e) => setF({ ...f, due_on: e.target.value })} />
            <small>Empty: set from the block's inspection priority</small></label>
        </div>
        <label className="field"><span>Instructions</span><textarea className="input" maxLength={2000} style={{ height: 70, paddingTop: 8 }} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} /></label>
        <div className="actions"><button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" disabled={busy || !f.assigned_to} data-testid="assign-submit">Assign task</button></div>
      </form>
    </Modal>
  );
}
