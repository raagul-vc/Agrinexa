import { useEffect, useMemo, useState, type FormEvent } from "react";
import { AlertTriangle, ChevronRight, ClipboardPlus, Droplets, Flower2, Info, Leaf, Lightbulb, Search } from "lucide-react";
import { api, TEAM_LABEL, TEAM_SHORT, type Team } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, Empty, ErrorBox, Modal, Spinner, fmt } from "../../ui";
import { AskForm, ConsultStatus, ReplyForm, type Consultation } from "../expert/Consult";
import { WorkerPicker } from "../../WorkerPicker";

type Group = "pollination" | "nutrition" | "water" | "health";
type Severity = "high" | "medium" | "low";
interface Deficit { code: string; module: string; group: Group; group_label: string; label: string; value: number | string | null; source: string }
interface Item { nutrient: string; name: string; product: string; dose_kg_per_palm_range: string; how: string }
interface Solution {
  code: string; team: Team; team_label: string; title: string; module: string; detail: string; steps: string[];
  deficit_codes: string[]; executed_as?: string; nutrient_focus?: string; items?: Item[]; dose_is_indicative?: boolean;
  rounds?: string;
}
interface BlockSol {
  block_id: number; code: string; deficits: Deficit[]; solutions: Solution[]; groups: Group[];
  severity: Severity; primary_issue: string; latest_yield_t_ha: number | null; vs_peer_pct: number | null; plant_age_years: number | null;
  female_pct?: number | null;
}
interface SolRes {
  estate: { id: number; name: string; data_class: string }; rules: Record<string, number>;
  rain: { mean_mm_month: number; months: string[]; latest_mm: number; latest_ym: string } | null;
  humidity: { rh_mean_pct: number | null } | null; analytics_error: string | null; blocks: BlockSol[];
  summary: { blocks: number; blocks_with_deficits: number; by_team: Record<string, number>; by_severity: Record<Severity, number> };
}

const TEAM_ICON: Record<string, typeof Leaf> = { pollination: Flower2, nutrition: Leaf, field_health: Droplets };
const GROUP_TONE: Record<Group, string> = { pollination: "info", nutrition: "warn", water: "brand", health: "bad" };
const GROUP_SHORT: Record<Group, string> = { pollination: "M1", nutrition: "M2", water: "Water", health: "Health" };
const SEV_LABEL: Record<Severity, string> = { high: "HIGH", medium: "MEDIUM", low: "LOW" };
const today = () => new Date().toISOString().slice(0, 10);
const natural = (a: BlockSol, b: BlockSol) => a.code.localeCompare(b.code, undefined, { numeric: true });
const peer = (v: number | null) => (v == null ? "–" : `${v > 0 ? "+" : ""}${fmt(v, 1)}%`);

/** Module 3: every block as a compact risk tile; a click opens its problems + one bundled solution per worker team. */
export default function Solutions({ estateId, focusBlock }: { estateId: number; focusBlock?: number | null }) {
  const { data, error, loading } = useLoad(() => api<SolRes>(`/api/feature3/solutions?estate_id=${estateId}`), [estateId]);
  const [q, setQ] = useState("");
  const [sev, setSev] = useState<Severity | "all">("all");
  const [open, setOpen] = useState<number | null>(null);
  const [consults, setConsults] = useState<Consultation[]>([]);
  const loadConsults = () => api<Consultation[]>(`/api/feature3/consultations?estate_id=${estateId}`).then(setConsults).catch(() => setConsults([]));
  useEffect(() => { loadConsults(); }, [estateId]); // eslint-disable-line
  useEffect(() => { if (focusBlock && data?.blocks.some((b) => b.block_id === focusBlock)) setOpen(focusBlock); }, [focusBlock, data]);
  const all = useMemo(() => [...(data?.blocks ?? [])].sort(natural), [data]);
  if (error) return <ErrorBox msg={error} />;
  if (loading || !data) return <Card><Spinner label="Loading block solutions" /></Card>;

  const by = data.summary.by_severity;
  const needle = q.trim().toLowerCase();
  const list = all.filter((b) => (sev === "all" || b.severity === sev) && (!needle || b.code.toLowerCase().includes(needle)));
  const high = all.filter((b) => b.severity === "high");
  const r = data.rules;
  const current = all.find((b) => b.block_id === open) ?? null;
  const pills: [Severity | "all", string, number][] = [["all", "All Blocks", data.summary.blocks], ["high", "High Risk", by.high], ["medium", "Medium", by.medium], ["low", "Low Risk", by.low]];
  return (
    <div className="grid" style={{ gap: 12 }} data-testid="solutions">
      <div className="card card-pad" style={{ display: "grid", gap: 10 }}>
        <div className="sol-bar">
          <label className="sol-search"><Search size={15} />
            <input className="input" placeholder="Search Block ID (e.g. B001)" value={q} onChange={(e) => setQ(e.target.value)} data-testid="sol-search" aria-label="Search block" /></label>
          <div className="sol-pills" role="tablist" data-testid="sev-pills">
            {pills.map(([k, label, n]) => <button key={k} type="button" role="tab" aria-selected={sev === k} className={`sol-pill ${k}${sev === k ? " on" : ""}`}
              onClick={() => setSev(k)} data-testid={`sev-${k}`}>{label} <b>({n})</b></button>)}
          </div>
        </div>
        <details className="sol-rules"><summary><Info size={14} />How blocks are rated</summary><div>
          <b>High</b>: low fruit set (&lt; {r.fruit_set_low_pct}%), few male flowers (female &gt; {r.female_ratio_high_pct}%), harvest &lt; {r.below_peer_pct}% vs similar-age blocks,
          a strong nutrient imbalance in the leaf test, an open pest / disease report, or 3+ active deficits. <b>Medium</b>: 1–2 active deficits. <b>Low</b>: none, or only a stale capture.
          Other rules: female ratio &lt; {r.female_ratio_low_pct}%, rain &lt; {r.rain_low_mm_month} or &gt; {r.rain_high_mm_month} mm/month (with humidity ≥ {r.rh_high_pct}%),
          soil pH &lt; {r.soil_ph_low}, low leaf nutrients. Fertiliser doses are indicative; the agronomist confirms them.
          {data.rain && <> Estate rain: <b>{data.rain.mean_mm_month} mm/month</b> (last 3 months), <b>{data.rain.latest_mm} mm</b> in {data.rain.latest_ym}.</>}
          {data.humidity?.rh_mean_pct != null && <> Humidity, last 7 days: <b>{data.humidity.rh_mean_pct}%</b>.</>}
        </div></details>
        {high.length > 0 && sev === "all" && !needle && <div className="sol-strip" data-testid="priority-strip">
          <span className="sev high">PRIORITY</span>
          {high.slice(0, 12).map((b) => <button key={b.block_id} type="button" className="badge bad" style={{ border: 0, cursor: "pointer" }} onClick={() => setOpen(b.block_id)}>{b.code}</button>)}
          {high.length > 12 && <button type="button" className="btn ghost sm" onClick={() => setSev("high")}>+{high.length - 12} more</button>}
        </div>}
      </div>
      {data.analytics_error && <div className="notice amber"><AlertTriangle size={16} /><div className="small">Module 2 data unavailable ({data.analytics_error}); only Module 1 rules were applied.</div></div>}
      {!list.length ? <Card><Empty title="No blocks match">{needle ? `No block code contains “${q}”.` : "No blocks at this risk level."}</Empty></Card> :
        <div className="sol-grid" data-testid="sol-grid">
          {list.map((b) => (
            <button key={b.block_id} type="button" className={`sol-tile sev-${b.severity}`} onClick={() => setOpen(b.block_id)} data-testid="solution-block" title={b.primary_issue}>
              <div className="top"><b>Block {b.code}</b><span className={`sev ${b.severity}`}>{SEV_LABEL[b.severity]}</span></div>
              <div className="foot"><em>Open solutions <ChevronRight size={12} style={{ verticalAlign: -2 }} /></em>
                {(() => { const c = consults.find((x) => x.block_id === b.block_id); return c ? <span className={`ask ${c.status}`} data-testid="tile-consult">{c.status === "pending" ? "· Asked agronomist" : "· Agronomist replied"}</span> : null; })()}</div>
            </button>))}
        </div>}
      {current && <BlockDetail estateId={estateId} b={current} consults={consults.filter((c) => c.block_id === current.block_id)} onChanged={loadConsults} onClose={() => setOpen(null)} />}
    </div>
  );
}

const SOL_ORDER: Record<string, number> = { assisted_pollination: 0, fertiliser: 1, moisture_conservation: 2, crop_health: 3, capture_inspection: 4 };

function BlockDetail({ estateId, b, consults, onChanged, onClose }: { estateId: number; b: BlockSol; consults: Consultation[]; onChanged(): void; onClose(): void }) {
  const { can } = useAuth();
  const [assign, setAssign] = useState<Solution | null>(null);
  const manager = can("admin", "manager");
  const expert = can("agronomist", "admin");
  const sols = [...b.solutions].sort((x, y) => (SOL_ORDER[x.code] ?? 9) - (SOL_ORDER[y.code] ?? 9));
  const general = consults.filter((c) => !b.solutions.some((s) => s.code === c.solution_code));
  if (assign) return <AssignModal estateId={estateId} b={b} s={assign} onClose={() => setAssign(null)} />;
  return (
    <Modal title={`Block ${b.code} · Solutions`} onClose={onClose} wide>
      <div className="grid" style={{ gap: 14 }} data-testid="block-detail">
        <div className="sol-facts">
          <span className={`sev ${b.severity}`} style={{ fontSize: 11, fontWeight: 700, padding: "2px 8px", borderRadius: 6 }}>{SEV_LABEL[b.severity]} RISK</span>
          <span>Latest yield<b>{b.latest_yield_t_ha == null ? "–" : `${fmt(b.latest_yield_t_ha, 2)} t/Ha`}</b></span>
          <span>vs Peer<b>{peer(b.vs_peer_pct)}</b></span>
          <span>Palm age<b>{b.plant_age_years == null ? "–" : `${fmt(b.plant_age_years, 0)} yrs`}</b></span>
          <span>Female flowers<b>{b.female_pct == null ? "–" : `${fmt(b.female_pct, 0)}%`}</b></span>
        </div>
        <div>
          <div className="small muted" style={{ marginBottom: 6 }}>Problems found</div>
          {b.deficits.length ? <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }} data-testid="problem-pills">
            {b.deficits.map((d) => <span key={d.code} className={`badge ${GROUP_TONE[d.group] ?? ""}`} title={`${d.group_label} · ${d.source}`}><b style={{ marginRight: 4 }}>{GROUP_SHORT[d.group]}</b>{d.label}</span>)}
          </div> : <span className="badge good">No active deficit – keep the routine round</span>}
        </div>
        {sols.map((s) => { const I = TEAM_ICON[s.team] ?? Lightbulb; const poll = s.code === "assisted_pollination";
          const mine = consults.filter((c) => c.solution_code === s.code); const pending = mine.some((c) => c.status === "pending"); return (
          <div key={s.team} className={poll ? "sol-poll" : undefined} style={{ display: "grid", gap: 6, borderTop: poll ? undefined : "1px solid var(--line)", paddingTop: 10 }} data-testid={poll ? "pollination-plan" : "team-solution"}>
            <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}><I size={16} /><b>{s.title}</b>
              {poll && <span className="badge info">Pollen spray · {s.rounds ?? "2-4"} rounds</span>}
              <span className="badge outline">{s.team_label}</span></span>
            {poll && <div className="small">Few male flowers or low fruit set in this block: the AI recommends assisted pollination with a pollen + talc spray on receptive female flowers.</div>}
            {s.items?.length ? <ul className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 2 }}>
              {s.items.map((it) => <li key={it.nutrient}><b>{it.name}</b>: {it.product}, {it.dose_kg_per_palm_range} kg/palm{it.nutrient === "pH" ? "" : "/yr"} – {it.how}</li>)}</ul>
              : <ul className="small muted" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 2 }}>{s.steps.map((x, i) => <li key={i}>{x}</li>)}</ul>}
            {mine.map((c) => <div key={c.id} style={{ display: "grid", gap: 6 }}><ConsultStatus c={c} compact />
              {expert && c.status === "pending" && <ReplyForm c={c} onDone={onChanged} />}</div>)}
            {manager && <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-start" }}>
              <button className="btn sm primary" onClick={() => setAssign(s)} data-testid="assign-solution">
                <ClipboardPlus size={14} />Assign {TEAM_SHORT[s.team]} team (M4)</button>
              {!pending && <AskForm estateId={estateId} blockId={b.block_id} code={s.code} title={s.title} onDone={onChanged} />}</div>}
          </div>); })}
        {general.map((c) => <div key={c.id} style={{ display: "grid", gap: 6 }}><ConsultStatus c={c} />
          {expert && c.status === "pending" && <ReplyForm c={c} onDone={onChanged} />}</div>)}
        {manager && !b.solutions.length && !general.some((c) => c.status === "pending") &&
          <AskForm estateId={estateId} blockId={b.block_id} code="" title="Block plan" onDone={onChanged} />}
      </div>
    </Modal>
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
