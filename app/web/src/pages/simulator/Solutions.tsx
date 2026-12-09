import { useState, type FormEvent } from "react";
import { AlertTriangle, ClipboardPlus, Droplets, Flower2, Info, Leaf, Lightbulb, ScanSearch } from "lucide-react";
import { api } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, Empty, ErrorBox, Modal, Spinner } from "../../ui";

interface Deficit { code: string; module: "M1" | "M2"; label: string; value: number | string | null; source: string }
interface Solution {
  code: string; title: string; module: "M1" | "M2"; detail: string; executed_as?: string; product?: string;
  nutrient_focus?: string; dose_kg_per_palm_range?: string; dose_is_indicative?: boolean; rounds?: string;
}
interface BlockSol { block_id: number; code: string; deficits: Deficit[]; solutions: Solution[] }
interface SolRes {
  estate: { id: number; name: string; data_class: string }; rules: Record<string, number>;
  rain: { mean_mm_month: number; months: string[] } | null; analytics_error: string | null; blocks: BlockSol[];
  summary: { blocks: number; blocks_with_deficits: number; by_solution: Record<string, number> };
}
interface Assignee { id: number; name: string; role: string; open_tasks: number }

const ICON: Record<string, typeof Leaf> = {
  assisted_pollination: Flower2, fertiliser: Leaf, moisture_conservation: Droplets, capture_inspection: ScanSearch, general_inspection: ScanSearch,
};
const today = () => new Date().toISOString().slice(0, 10);

/** Module 3: rule-based block solutions built from Module 1 + Module 2 deficits, with one-click assignment (Module 4). */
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
  const manager = can("agronomist", "admin");
  return (
    <Card title="Block solutions" sub={`${data.summary.blocks_with_deficits} of ${data.summary.blocks} blocks have an active deficit`} icon={<Lightbulb size={16} />}>
      <div className="grid" style={{ gap: 14 }} data-testid="solutions">
        <div className="notice"><Info size={16} /><div className="small">
          Rule-based from measured Module 1 (flowers, female / male ratio, fruit set, capture dates) and Module 2 (leaf DRIS, rainfall, yield vs peers)
          data. Thresholds: female ratio &gt; {data.rules.female_ratio_high_pct}% or &lt; {data.rules.female_ratio_low_pct}%, fruit set &lt; {data.rules.fruit_set_low_pct}%,
          rain &lt; {data.rules.rain_low_mm_month} mm/month, yield &lt; {data.rules.below_peer_pct}% vs peers. Fertiliser doses are indicative; the agronomist confirms them.
          {data.rain && <> Estate rain, last 3 months: <b>{data.rain.mean_mm_month} mm/month</b>.</>}
        </div></div>
        {data.analytics_error && <div className="notice amber"><AlertTriangle size={16} /><div className="small">Module 2 data unavailable ({data.analytics_error}); only Module 1 rules were applied.</div></div>}
        {!list.length ? <Empty title="No deficits found">{captureOnly.length ? `${captureOnly.length} blocks only need a fresh capture.` : "Every block is within the rules."}</Empty> :
          <div className="grid g-2" style={{ gap: 12 }}>
            {list.map((b) => (
              <section key={b.block_id} className="card card-pad" style={{ display: "grid", gap: 10, borderColor: b.block_id === focusBlock ? "var(--brand)" : undefined }} data-testid="solution-block">
                <b style={{ fontSize: 16 }}>Block {b.code}</b>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {b.deficits.map((d) => <span key={d.code} className={`badge ${d.module === "M1" ? "info" : "warn"}`} title={d.source}>{d.module} · {d.label}</span>)}
                </div>
                {b.solutions.map((s) => { const I = ICON[s.code] ?? Lightbulb; return (
                  <div key={s.code + (s.nutrient_focus ?? "")} style={{ display: "grid", gap: 6, borderTop: "1px solid var(--line)", paddingTop: 8 }}>
                    <span style={{ display: "flex", gap: 8, alignItems: "center" }}><I size={16} /><b>{s.title}</b><span className="badge outline">{s.module}</span></span>
                    <span className="small muted">{s.detail}</span>
                    {manager && <div><button className="btn sm primary" onClick={() => setAssign({ b, s })} data-testid="assign-solution">
                      <ClipboardPlus size={14} />Assign inspection &amp; solution (M4)</button></div>}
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
  const who = useLoad(() => api<Assignee[]>(`/api/feature4/assignees?estate_id=${estateId}`), [estateId]);
  const detail = `${s.title}: ${s.detail}${s.nutrient_focus ? ` (nutrient: ${s.nutrient_focus})` : ""}`.slice(0, 2000);
  const [f, setF] = useState({ assigned_to: 0, due_on: "", instructions: b.deficits.map((d) => d.label).join("; ").slice(0, 2000) });
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true);
    try {
      const t = await api<{ id: number }>("/api/feature4/tasks", { method: "POST", json: { estate_id: estateId, block_id: b.block_id,
        assigned_to: f.assigned_to, due_on: f.due_on || null, instructions: f.instructions, solution_code: s.code, solution_detail: detail } });
      toast(`Task #${t.id} assigned for block ${b.code}`); onClose();
    } catch (err: any) { toast(err.message, true); } finally { setBusy(false); }
  };
  const workers = (who.data ?? []).slice().sort((x, y) => (x.role === "field" ? 0 : 1) - (y.role === "field" ? 0 : 1));
  return (
    <Modal title={`Assign · Block ${b.code}`} onClose={onClose}>
      <form onSubmit={submit} className="grid" style={{ gap: 12 }}>
        <div className="notice"><Lightbulb size={16} /><div className="small"><b>{s.title}</b><br />{s.detail}</div></div>
        <div className="form-grid">
          <label className="field"><span>Worker</span>
            <select className="input" required value={f.assigned_to || ""} onChange={(e) => setF({ ...f, assigned_to: Number(e.target.value) })} data-testid="assign-worker">
              <option value="" disabled>{who.loading ? "Loading…" : "Choose"}</option>
              {workers.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.role === "field" ? "Worker" : "Manager"}, {u.open_tasks} open)</option>)}
            </select></label>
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
