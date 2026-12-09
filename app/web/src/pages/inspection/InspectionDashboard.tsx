import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode, type RefObject } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, ClipboardCheck, Download, FlaskConical, Info, ListChecks, MessageSquarePlus, Mic, MicOff, RotateCcw, SlidersHorizontal, Sprout,
  ScanSearch, Settings2, ShieldCheck, Target, XCircle,
} from "lucide-react";
import { api, download } from "../../api";
import { useAuth, useDeepLinkBlock, useEstate, useLoad, useToast } from "../../state";
import { AuthImg, DataBadge, Empty, ErrorBox, Kpi, Modal, PageHead, Spinner, fmt, fmtDate, human } from "../../ui";

// ---------------------------------------------------------------- API types
type Band = "high" | "medium" | "low" | "none";
interface Reason { key: string; module: number; label: string; evidence: string; points: number; rule_points: number; suppressed: string | null; report_id?: number }
interface PrioBlock {
  block_id: number; code: string; planting_year: number | null; area_ha: number | null; score: number; band: Band; reasons: Reason[];
  open_reports: number; has_m2_data: boolean;
  active_task: { id: number; status: string; assignee: string; due_on: string; overdue: boolean } | null;
  last_inspection: { task_id: number; verified_on: string | null; outcome: string | null } | null;
}
interface Rules {
  points: Record<string, number>; report_points_cap: number; bands: { high: number; medium: number };
  followup_min_days: number; followup_max_days: number; cooldown_days: number; due_days: Record<Band, number>;
}
interface Priorities { estate: { id: number; name: string; data_class: string }; generated_on: string; method: string; rules: Rules; m2_mode: string | null; m2_error: string | null; bands: Partial<Record<Band, number>>; blocks: PrioBlock[] }
interface Report {
  id: number; block_id: number; block: string; palm_tag: string; category: string; severity: "low" | "medium" | "high"; description: string;
  observed_on: string; has_photo: boolean; status: string; task_id: number | null; dismiss_reason: string; data_class: string; reported_by: string; created_at: string;
}
export interface Task {
  id: number; estate_id: number; block_id: number; block: string; status: string; priority_score: number; priority_band: Band; due_on: string; overdue: boolean;
  assigned_to: number; assignee: string; created_by: string; created_at: string; outcome: string | null; completed_by_id: number | null;
  completed_by: string | null; completed_at: string | null; verified_by: string | null; verified_at: string | null; reopen_count: number;
  data_class: string; reason_count: number;
  reasons?: Reason[]; instructions?: string; found_categories?: string[]; palms_checked?: number | null; palms_affected?: number | null;
  finding_notes?: string; recommended_action?: string; has_photo?: boolean; verify_note?: string; cancel_reason?: string; started_at?: string | null;
  reports?: Report[];
  solution_code?: string; solution_detail?: string; solution_executed?: string | null; treatment_id?: number | null;
}
interface HitRate { verified_tasks: number; judged: number; confirmed: number; could_not_access: number; rate: number | null; note: string;
  by_signal: { key: string; module: number; label: string; n: number; confirmed: number; rate: number | null }[] }
interface Summary { tasks: Record<string, number>; overdue: number; mine_active: number; reports: Record<string, number>; median_days_to_verify: number | null; hit_rate: HitRate }
interface Assignee { id: number; name: string; role: string; open_tasks: number }

export const SOLUTION_LABEL: Record<string, string> = {
  assisted_pollination: "Assisted pollination (pollen spray)", fertiliser: "Fertiliser application",
  moisture_conservation: "Moisture conservation (mulch / silt pits)", pest_control: "Pest / disease control",
  capture_inspection: "Camera / Meta-glasses capture", general_inspection: "General inspection",
};
const EXECUTED_LABEL: Record<string, string> = {
  pollen_spray: "Pollen spray / assisted pollination", fertiliser: "Fertiliser applied", moisture_pruning: "Moisture conservation / pruning",
  pest_control: "Pest / disease control", no_action: "No action taken",
};
const SOLUTION_TO_EXECUTED: Record<string, string> = {
  assisted_pollination: "pollen_spray", fertiliser: "fertiliser", moisture_conservation: "moisture_pruning", pest_control: "pest_control",
};
const CATEGORIES = ["pest", "disease", "nutrient", "pollination", "water_drainage", "harvest_quality", "palm_damage", "other"];
const BAND_TONE: Record<Band, string> = { high: "bad", medium: "warn", low: "info", none: "" };
const STATUS_TONE: Record<string, string> = { open: "info", in_progress: "brand", completed: "warn", verified: "good", cancelled: "", linked: "brand", resolved: "good", dismissed: "" };
const MODULE_NAME: Record<number, string> = { 1: "M1 Pollination", 2: "M2 Self-Learning", 4: "M4 Field report" };
const today = () => new Date().toISOString().slice(0, 10);

function BandBadge({ b }: { b: Band }) { return <span className={`badge ${BAND_TONE[b]}`}>{b === "none" ? "No evidence" : `${b[0].toUpperCase()}${b.slice(1)}`}</span>; }
function StateBadge({ s }: { s: string }) { return <span className={`badge ${STATUS_TONE[s] ?? ""}`}><span className="dot" />{human(s)}</span>; }
const pctTxt = (v: number | null) => (v == null ? "–" : `${Math.round(v * 100)}%`);

// ---------------------------------------------------------------- page
type TabKey = "queue" | "tasks" | "reports" | "rules";

export default function InspectionDashboard() {
  const { estate, estateId } = useEstate();
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const tab = (sp.get("tab") as TabKey) || "queue";
  const setTab = (t: TabKey) => { const n = new URLSearchParams(sp); n.set("tab", t); setSp(n, { replace: true }); };
  const prio = useLoad(() => (estateId ? api<Priorities>(`/api/feature4/priorities?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const sum = useLoad(() => (estateId ? api<Summary>(`/api/feature4/summary?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const linkBlock = useDeepLinkBlock();
  const [reportOpen, setReportOpen] = useState(false);
  const [raiseFor, setRaiseFor] = useState<PrioBlock | null>(null);
  const [taskId, setTaskId] = useState<number | null>(null);
  const [tick, setTick] = useState(0);
  const refresh = () => { prio.reload(); sum.reload(); setTick((t) => t + 1); };
  const manager = can("admin", "manager");

  if (!estateId) return <Empty title="No estate selected">Add an estate in Settings first.</Empty>;
  const s = sum.data; const p = prio.data;
  const activeTasks = s ? s.tasks.open + s.tasks.in_progress + s.tasks.completed : null;

  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><ScanSearch size={14} /> Module 4</>} title="Inspection Agent"
        sub={<>Which blocks to inspect first, from field reports and Module 1–2 evidence. Inspections are done in the field and verified by a second person. {estate && <DataBadge c={estate.data_class} />}</>}
        actions={<>
          {manager && <button className="btn" onClick={() => download(`/api/feature4/export.csv?estate_id=${estateId}`, `inspections_${estate?.name ?? estateId}.csv`)}><Download size={15} />Export</button>}
          <button className="btn primary" onClick={() => setReportOpen(true)}><MessageSquarePlus size={15} />Report an issue</button>
        </>} />

      <div className="grid g-4">
        <Kpi icon={<Target size={18} />} tone="red" label="High-priority blocks" value={fmt(p?.bands.high ?? (p ? 0 : null))}
          hint={p ? `${fmt(p.bands.medium ?? 0)} medium · ${fmt(p.bands.low ?? 0)} low` : undefined} />
        <Kpi icon={<ListChecks size={18} />} tone="blue" label="Active inspections" value={fmt(activeTasks)}
          hint={s ? <>{s.overdue ? <span style={{ color: "var(--bad)" }}>{s.overdue} overdue</span> : "none overdue"} · {s.tasks.completed} awaiting verification</> : undefined} />
        <Kpi icon={<MessageSquarePlus size={18} />} tone="amber" label="Open field reports" value={fmt(s?.reports.open)}
          hint={s ? `${fmt(s.reports.linked)} linked to tasks · ${fmt(s.reports.resolved)} resolved` : undefined} />
        <Kpi icon={<ShieldCheck size={18} />} label="Issue confirmed on inspection" value={s?.hit_rate.rate != null ? pctTxt(s.hit_rate.rate) : "–"}
          hint={s ? (s.hit_rate.judged ? `${s.hit_rate.confirmed} of ${s.hit_rate.judged} verified inspections` : "No verified inspections yet") : undefined} />
      </div>

      <div className="notice"><Info size={16} /><div>{p?.method ?? "Rule-based triage from recorded evidence."} Each point value is shown next to its evidence, and a manager can change the weights under <b>Rules &amp; hit rate</b>.</div></div>
      {p?.m2_error && <div className="notice amber"><AlertTriangle size={16} /><div>{p.m2_error}. The queue uses field reports only until Module 2 can compute.</div></div>}

      <div className="seg" role="tablist" style={{ flexWrap: "wrap", alignSelf: "start" }}>
        {([["queue", "Priority queue"], ["tasks", `Inspections${activeTasks ? ` (${activeTasks})` : ""}`], ["reports", "Field reports"], ["rules", "Rules & hit rate"]] as [TabKey, string][])
          .map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}
      </div>

      {linkBlock != null && p && p.estate.id === estateId && (() => {
        const fb = p.blocks.find((b) => b.block_id === linkBlock);
        if (!fb) return null;
        return (
          <div className="notice" data-testid="flagged-block"><Target size={16} />
            <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", flex: 1, minWidth: 0 }}>
              <span>Block <b>{fb.code}</b> was flagged for inspection from another module · priority <BandBadge b={fb.band} /> score {fmt(fb.score)}</span>
              <span style={{ display: "flex", gap: 8, marginLeft: "auto", flexWrap: "wrap" }}>
                {fb.active_task ? <button className="btn sm" onClick={() => setTaskId(fb.active_task!.id)}>Open inspection #{fb.active_task.id}</button>
                  : manager && <button className="btn sm primary" onClick={() => setRaiseFor(fb)}>Raise inspection</button>}
                <button className="btn sm" onClick={() => setReportOpen(true)}><MessageSquarePlus size={14} />Report an issue</button>
                <button className="btn sm ghost" onClick={() => { const n = new URLSearchParams(sp); n.delete("block_id"); setSp(n, { replace: true }); }}>Dismiss</button>
              </span>
            </div>
          </div>);
      })()}

      {tab === "queue" && (prio.error ? <ErrorBox msg={prio.error} /> : !p ? <Spinner /> :
        <Queue p={p} manager={manager} focus={linkBlock} onRaise={setRaiseFor} onOpenTask={setTaskId} />)}
      {tab === "tasks" && <Tasks estateId={estateId} tick={tick} onOpen={setTaskId} />}
      {tab === "reports" && <Reports estateId={estateId} tick={tick} manager={manager} onChanged={refresh} />}
      {tab === "rules" && <RulesTab manager={manager} hit={s?.hit_rate ?? null} onSaved={refresh} />}

      {reportOpen && <ReportModal blockId={linkBlock} onClose={() => setReportOpen(false)} onDone={() => { setReportOpen(false); refresh(); }} />}
      {raiseFor && p && <RaiseModal block={raiseFor} rules={p.rules} onClose={() => setRaiseFor(null)}
        onDone={(id) => { setRaiseFor(null); refresh(); setTaskId(id); }} />}
      {taskId != null && <TaskModal id={taskId} onClose={() => setTaskId(null)} onChanged={refresh} />}
    </div>
  );
}

// ---------------------------------------------------------------- priority queue
function Evidence({ r }: { r: Reason }) {
  return (
    <div style={{ display: "grid", gap: 2, opacity: r.suppressed ? 0.6 : 1 }}>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <span className="badge outline">{MODULE_NAME[r.module] ?? `M${r.module}`}</span>
        <b style={{ fontSize: 13 }}>{r.label}</b>
        <span className="small muted num">{r.suppressed ? `+0 (rule ${r.rule_points})` : `+${fmt(r.points)}`}</span>
      </div>
      <div className="small muted">{r.evidence}{r.suppressed ? ` · not counted: ${r.suppressed}` : ""}</div>
    </div>
  );
}

function Queue({ p, manager, focus, onRaise, onOpenTask }: { p: Priorities; manager: boolean; focus: number | null; onRaise(b: PrioBlock): void; onOpenTask(id: number): void }) {
  const [showAll, setShowAll] = useState(false);
  const [open, setOpen] = useState<number | null>(focus);
  const rows = useMemo(() => (showAll ? p.blocks : p.blocks.filter((b) => b.score > 0 || b.active_task || b.block_id === focus)), [p, showAll, focus]);
  useEffect(() => {
    if (focus == null) return;
    setOpen(focus);
    document.getElementById(`m4-block-${focus}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focus, p]);
  const hidden = p.blocks.length - p.blocks.filter((b) => b.score > 0 || b.active_task).length;
  const max = Math.max(1, ...p.blocks.map((b) => b.score));
  return (
    <section className="card">
      <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}>
        <h3><Target size={16} />Blocks to inspect<span className="sub">· {p.estate.name}, as of {fmtDate(p.generated_on)}</span></h3>
        {hidden > 0 && <button className="btn sm ghost" onClick={() => setShowAll(!showAll)}>{showAll ? "Hide" : "Show"} {hidden} block{hidden === 1 ? "" : "s"} with no evidence</button>}
      </div>
      {!rows.length ? <Empty title="No block has evidence that needs an inspection" icon={<CheckCircle2 size={22} />}>
        Field reports, Module 1 fruit set, Module 2 leaf / yield signals and unverified treatments will appear here.</Empty> :
        <div className="table-wrap"><table className="t">
          <thead><tr><th>#</th><th>Block</th><th>Priority</th><th>Evidence</th><th>Inspection</th><th /></tr></thead>
          <tbody>
            {rows.map((b, i) => (
              <tr key={b.block_id} id={`m4-block-${b.block_id}`} style={{ cursor: "pointer", verticalAlign: "top", ...(b.block_id === focus ? { background: "var(--brand-soft, #e8f1fb)" } : {}) }} onClick={() => setOpen(open === b.block_id ? null : b.block_id)}>
                <td className="num muted">{b.score > 0 ? i + 1 : "–"}</td>
                <td><b>{b.code}</b>{b.planting_year && <div className="small muted">planted {b.planting_year}</div>}</td>
                <td style={{ minWidth: 120 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}><BandBadge b={b.band} /><span className="num small">{fmt(b.score)}</span></div>
                  <div style={{ height: 5, borderRadius: 3, background: "var(--surface-3)", marginTop: 6 }}>
                    <div style={{ width: `${(b.score / max) * 100}%`, height: "100%", borderRadius: 3, background: b.band === "high" ? "var(--bad)" : b.band === "medium" ? "var(--warn)" : "var(--brand)" }} />
                  </div>
                </td>
                <td style={{ minWidth: 260 }}>
                  {!b.reasons.length ? <span className="small muted">No recorded evidence</span> : open === b.block_id
                    ? <div style={{ display: "grid", gap: 10 }}>{b.reasons.map((r, k) => <Evidence key={k} r={r} />)}
                        <div className="small" style={{ display: "flex", gap: 12, flexWrap: "wrap" }} onClick={(e) => e.stopPropagation()}>
                          {b.reasons.some((r) => r.module === 2) && <Link to={`/learning?block_id=${b.block_id}`}>Open in Self-Learning</Link>}
                          {b.reasons.some((r) => r.module === 1) && <Link to="/pollination/census">Open field census</Link>}
                          {b.has_m2_data && <Link to={`/simulator?block_id=${b.block_id}`}><FlaskConical size={12} /> Test a scenario</Link>}
                        </div></div>
                    : <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {b.reasons.map((r, k) => <span key={k} className={`badge ${r.suppressed ? "" : r.module === 4 ? "warn" : "brand"}`} title={r.evidence}>{r.label}</span>)}
                        <span className="small muted">details ▾</span></div>}
                </td>
                <td className="small" style={{ minWidth: 150 }}>
                  {b.active_task ? <>
                    <StateBadge s={b.active_task.status} />
                    <div className="muted" style={{ marginTop: 4 }}>{b.active_task.assignee} · due {fmtDate(b.active_task.due_on)}</div>
                    {b.active_task.overdue && <div style={{ color: "var(--bad)" }}>Overdue</div>}
                  </> : b.last_inspection ? <span className="muted">Last verified {fmtDate(b.last_inspection.verified_on)} · {human(b.last_inspection.outcome)}</span>
                    : <span className="muted">Never inspected here</span>}
                </td>
                <td onClick={(e) => e.stopPropagation()} style={{ textAlign: "right" }}>
                  {b.active_task ? <button className="btn sm" onClick={() => onOpenTask(b.active_task!.id)}>Open</button>
                    : manager ? <button className="btn sm primary" onClick={() => onRaise(b)}>Raise inspection</button> : null}
                </td>
              </tr>))}
          </tbody>
        </table></div>}
    </section>
  );
}

// ---------------------------------------------------------------- tasks
function Tasks({ estateId, tick, onOpen }: { estateId: number; tick: number; onOpen(id: number): void }) {
  const [f, setF] = useState<"active" | "mine" | "completed" | "verified" | "cancelled" | "all">("active");
  const q = f === "mine" ? "status=active&mine=true" : f === "all" ? "" : `status=${f}`;
  const { data, error } = useLoad(() => api<Task[]>(`/api/feature4/tasks?estate_id=${estateId}&${q}`), [estateId, q, tick]);
  return (
    <section className="card">
      <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}>
        <h3><ClipboardCheck size={16} />Inspections</h3>
        <div className="seg" style={{ flexWrap: "wrap" }}>
          {([["active", "Active"], ["mine", "Assigned to me"], ["completed", "Awaiting verification"], ["verified", "Verified"], ["cancelled", "Cancelled"], ["all", "All"]] as const)
            .map(([k, l]) => <button key={k} className={f === k ? "on" : ""} onClick={() => setF(k)}>{l}</button>)}
        </div>
      </div>
      {error ? <ErrorBox msg={error} /> : !data ? <Spinner /> : !data.length ? <Empty title="No inspections here">Raise one from the priority queue.</Empty> :
        <div className="table-wrap"><table className="t">
          <thead><tr><th>#</th><th>Block</th><th>Priority</th><th>Status</th><th>Worker</th><th>Due</th><th>Outcome</th></tr></thead>
          <tbody>{data.map((t) => (
            <tr key={t.id} style={{ cursor: "pointer" }} onClick={() => onOpen(t.id)}>
              <td className="num muted">{t.id}</td><td><b>{t.block}</b> <DataBadge c={t.data_class} /></td>
              <td><BandBadge b={t.priority_band} /> <span className="small num muted">{fmt(t.priority_score)}</span></td>
              <td><StateBadge s={t.status} />{t.reopen_count > 0 && <span className="small muted"> · reopened {t.reopen_count}×</span>}</td>
              <td>{t.assignee}</td>
              <td style={{ color: t.overdue ? "var(--bad)" : undefined }}>{fmtDate(t.due_on)}{t.overdue && " · overdue"}</td>
              <td>{t.outcome ? human(t.outcome) : "–"}</td>
            </tr>))}</tbody>
        </table></div>}
    </section>
  );
}

export function TaskModal({ id, onClose, onChanged }: { id: number; onClose(): void; onChanged(): void }) {
  const { user, can } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const { data: t, error, setData } = useLoad(() => api<Task>(`/api/feature4/tasks/${id}`), [id]);
  const [mode, setMode] = useState<"view" | "complete" | "reopen" | "cancel">("view");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const manager = can("admin", "manager");
  const act = async (fn: () => Promise<Task>, msg: string) => {
    setBusy(true);
    try { const r = await fn(); setData(r); setMode("view"); setNote(""); toast(msg); onChanged(); }
    catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  if (error) return <Modal title="Inspection" onClose={onClose}><ErrorBox msg={error} /></Modal>;
  if (!t) return <Modal title="Inspection" onClose={onClose}><Spinner /></Modal>;
  const mine = user?.id === t.assigned_to;
  const canWork = (mine || manager) && (t.status === "open" || t.status === "in_progress");
  const verifier = can("admin", "manager", "agronomist");
  const canVerify = verifier && t.status === "completed" && t.completed_by_id !== user?.id;
  const confirmed = t.outcome === "issue_confirmed";
  const post = (path: string, json: unknown) => api<Task>(`/api/feature4/tasks/${t.id}/${path}`, { method: "POST", json });

  return (
    <Modal title={`Inspection #${t.id} · Block ${t.block}`} onClose={onClose}>
      <div style={{ display: "grid", gap: 14 }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <StateBadge s={t.status} /><BandBadge b={t.priority_band} /><DataBadge c={t.data_class} />
          <span className="small muted">Inspector <b>{t.assignee}</b> · due {fmtDate(t.due_on)}{t.overdue && <span style={{ color: "var(--bad)" }}> (overdue)</span>} · raised by {t.created_by}</span>
        </div>
        {t.solution_code && <div className="notice" data-testid="task-solution"><Sprout size={16} /><div>
          <b>Solution to apply: {SOLUTION_LABEL[t.solution_code] ?? human(t.solution_code)}</b>
          {t.solution_detail && <div className="small">{t.solution_detail}</div>}</div></div>}
        {t.instructions && <div className="small"><b>Instructions:</b> {t.instructions}</div>}
        <div>
          <div className="small" style={{ fontWeight: 600, marginBottom: 6 }}>Why this inspection was raised (snapshot, score {fmt(t.priority_score)})</div>
          {t.reasons?.length ? <div style={{ display: "grid", gap: 8 }}>{t.reasons.map((r, k) => <Evidence key={k} r={r} />)}</div>
            : <div className="small muted">No recorded evidence: a routine inspection.</div>}
        </div>
        {!!t.reports?.length && (
          <div>
            <div className="small" style={{ fontWeight: 600, marginBottom: 6 }}>Linked field reports ({t.reports.length})</div>
            <div style={{ display: "grid", gap: 8 }}>{t.reports.map((r) => <ReportLine key={r.id} r={r} />)}</div>
          </div>)}
        {t.outcome && (
          <div className="card card-pad" style={{ display: "grid", gap: 6, background: "var(--surface-2)" }}>
            <b>Finding: {human(t.outcome)}{t.found_categories?.length ? ` · ${t.found_categories.map(human).join(", ")}` : ""}</b>
            {t.solution_executed && <span className="small"><b>Action taken:</b> {EXECUTED_LABEL[t.solution_executed] ?? human(t.solution_executed)}</span>}
            {t.treatment_id && <span className="small"><b>Logged to Module 2</b> as treatment #{t.treatment_id} (after verification)</span>}
            {(t.palms_checked != null || t.palms_affected != null) && <span className="small">Palms checked {fmt(t.palms_checked)} · affected {fmt(t.palms_affected)}</span>}
            <span className="small">{t.finding_notes}</span>
            {t.recommended_action && <span className="small"><b>Recommended action:</b> {t.recommended_action}</span>}
            <span className="small muted">by {t.completed_by} {t.completed_at && `on ${fmtDate(t.completed_at)}`}{t.verified_by && ` · verified by ${t.verified_by} on ${fmtDate(t.verified_at)}`}</span>
            {t.has_photo && <AuthImg src={`/api/feature4/tasks/${t.id}/photo`} alt="Inspection photo" className="m4-photo" />}
          </div>)}
        {t.verify_note && <div className="small"><b>{t.status === "verified" ? "Verifier note" : "Sent back"}:</b> {t.verify_note}</div>}
        {t.cancel_reason && <div className="small"><b>Cancelled:</b> {t.cancel_reason}</div>}
        {t.status === "verified" && confirmed && (
          <div className="notice" data-testid="m4-next-steps"><Info size={16} /><div style={{ display: "grid", gap: 8 }}>
            <span>Issue confirmed and verified. Next steps in the other modules:</span>
            <span style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button className="btn sm primary" onClick={() => { onClose(); navigate(`/learning?block_id=${t.block_id}&tab=treatments`); }}><Sprout size={14} />Log Treatment (M2)</button>
              <button className="btn sm" onClick={() => { onClose(); navigate(`/simulator?block_id=${t.block_id}`); }}><SlidersHorizontal size={14} />Test Yield Impact (M3)</button>
              {t.found_categories?.includes("pollination") && <Link className="btn sm ghost" to="/pollination/census">Field census (M1)</Link>}
            </span></div></div>)}

        {mode === "complete" && <CompleteForm taskId={t.id} solution={t.solution_code} onCancel={() => setMode("view")}
          onDone={(r) => { setData(r); setMode("view"); toast("Inspection submitted for verification"); onChanged(); }} />}
        {(mode === "reopen" || mode === "cancel") && (
          <form className="grid" style={{ gap: 10 }} onSubmit={(e) => { e.preventDefault();
            act(() => mode === "reopen" ? post("verify", { decision: "reopen", note }) : post("cancel", { reason: note }),
              mode === "reopen" ? "Sent back to the inspector" : "Inspection cancelled"); }}>
            <label className="field"><span>{mode === "reopen" ? "What needs to be re-checked?" : "Reason for cancelling"}</span>
              <textarea className="input" style={{ height: 70, paddingTop: 8 }} minLength={3} required value={note} onChange={(e) => setNote(e.target.value)} /></label>
            <div className="actions"><button className="btn" type="button" onClick={() => setMode("view")}>Back</button>
              <button className="btn primary" disabled={busy}>{mode === "reopen" ? "Send back" : "Cancel inspection"}</button></div>
          </form>)}

        {mode === "view" && (
          <div className="actions" style={{ flexWrap: "wrap" }}>
            {t.status === "open" && canWork && <button className="btn" disabled={busy} onClick={() => act(() => post("start", {}), "Inspection started")}>Start</button>}
            {canWork && <button className="btn primary" onClick={() => setMode("complete")}><ClipboardCheck size={15} />Record finding</button>}
            {canVerify && <>
              <button className="btn primary" disabled={busy} onClick={() => act(() => post("verify", { decision: "accept", note: "" }), "Inspection verified")}><ShieldCheck size={15} />Verify</button>
              <button className="btn" onClick={() => setMode("reopen")}><RotateCcw size={15} />Send back</button>
            </>}
            {verifier && t.status === "completed" && t.completed_by_id === user?.id && <span className="small muted">You recorded this finding, so a different manager, agronomist or admin must verify it.</span>}
            {manager && (t.status === "open" || t.status === "in_progress") && <button className="btn ghost" onClick={() => setMode("cancel")}><XCircle size={15} />Cancel</button>}
            {!canWork && !manager && !canVerify && t.status !== "verified" && t.status !== "cancelled" && <span className="small muted">Only the assigned worker can record this finding.</span>}
          </div>)}
      </div>
    </Modal>
  );
}

function CompleteForm({ taskId, solution, onCancel, onDone }: { taskId: number; solution?: string; onCancel(): void; onDone(t: Task): void }) {
  const toast = useToast();
  const prescribed = solution ? SOLUTION_TO_EXECUTED[solution] : undefined;
  const [outcome, setOutcome] = useState(prescribed ? "solution_applied_ok" : "issue_confirmed");
  const [executed, setExecuted] = useState(prescribed ?? "no_action");
  const [cats, setCats] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    fd.set("outcome", outcome); fd.set("found_categories", outcome === "issue_confirmed" ? cats.join(",") : "");
    fd.set("solution_executed", executed);
    for (const k of ["palms_checked", "palms_affected"]) if (!fd.get(k)) fd.delete(k);
    const ph = fd.get("photo"); if (ph instanceof File && !ph.name) fd.delete("photo");
    setBusy(true);
    try { onDone(await api<Task>(`/api/feature4/tasks/${taskId}/complete`, { method: "POST", body: fd })); }
    catch (err: any) { toast(err.message, true); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="grid" style={{ gap: 12, borderTop: "1px solid var(--line)", paddingTop: 12 }}>
      <div className="seg" style={{ flexWrap: "wrap" }}>
        {[["solution_applied_ok", "Solution applied OK"], ["issue_confirmed", "Issue confirmed"], ["needs_followup", "Needs follow-up"],
          ["no_issue", "No issue found"], ["could_not_access", "Could not access"]].map(([k, l]) =>
          <button type="button" key={k} className={outcome === k ? "on" : ""} onClick={() => setOutcome(k)}>{l}</button>)}
      </div>
      <label className="field"><span>Action you carried out</span>
        <select className="input" value={executed} onChange={(e) => setExecuted(e.target.value)} data-testid="executed">
          {Object.entries(EXECUTED_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        {outcome === "solution_applied_ok" && executed === "no_action" && <small style={{ color: "var(--bad)" }}>Choose the solution you applied.</small>}</label>
      {outcome === "issue_confirmed" && (
        <div className="field"><span>What was found (one or more)</span>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {CATEGORIES.map((c) => <button type="button" key={c} className={`badge ${cats.includes(c) ? "brand" : "outline"}`} style={{ cursor: "pointer", border: 0 }}
              aria-pressed={cats.includes(c)} onClick={() => setCats(cats.includes(c) ? cats.filter((x) => x !== c) : [...cats, c])}>{human(c)}</button>)}
          </div></div>)}
      <div className="form-grid">
        <label className="field"><span>Palms checked</span><input className="input" name="palms_checked" type="number" min={0} /></label>
        <label className="field"><span>Palms affected</span><input className="input" name="palms_affected" type="number" min={0} /></label>
      </div>
      <label className="field"><span>Notes (what you saw, where)</span><textarea className="input" name="finding_notes" required minLength={3} style={{ height: 80, paddingTop: 8 }} /></label>
      <label className="field"><span>Recommended action</span><input className="input" name="recommended_action" maxLength={2000} /></label>
      <label className="field"><span>Photo (optional, JPG / PNG)</span><input className="input" name="photo" type="file" accept="image/jpeg,image/png" capture="environment" style={{ paddingTop: 7 }} /></label>
      <div className="actions"><button type="button" className="btn" onClick={onCancel}>Back</button>
        <button className="btn primary" disabled={busy || (outcome === "issue_confirmed" && !cats.length) || (outcome === "solution_applied_ok" && executed === "no_action")}>Submit for verification</button></div>
    </form>
  );
}

function RaiseModal({ block, rules, onClose, onDone }: { block: PrioBlock; rules: Rules; onClose(): void; onDone(id: number): void }) {
  const { estateId } = useEstate();
  const toast = useToast();
  const who = useLoad(() => api<Assignee[]>(`/api/feature4/assignees?estate_id=${estateId}`), [estateId]);
  const [form, setForm] = useState({ assigned_to: 0, due_on: "", instructions: "", solution_code: "", solution_detail: "" });
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true);
    try {
      const t = await api<Task>("/api/feature4/tasks", { method: "POST", json: { estate_id: estateId, block_id: block.block_id,
        assigned_to: form.assigned_to, due_on: form.due_on || null, instructions: form.instructions,
        solution_code: form.solution_code, solution_detail: form.solution_detail } });
      toast(`Inspection #${t.id} raised for ${block.code}`); onDone(t.id);
    } catch (err: any) { toast(err.message, true); } finally { setBusy(false); }
  };
  return (
    <Modal title={`Raise inspection · Block ${block.code}`} onClose={onClose}>
      <form onSubmit={submit} className="grid" style={{ gap: 12 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}><BandBadge b={block.band} /><span className="small muted">score {fmt(block.score)} · the evidence below is saved with the task</span></div>
        {block.reasons.length ? <div style={{ display: "grid", gap: 8 }}>{block.reasons.map((r, k) => <Evidence key={k} r={r} />)}</div>
          : <div className="small muted">No recorded evidence: this will be a routine inspection.</div>}
        <div className="form-grid">
          <label className="field"><span>Assign to worker</span>
            <select className="input" required value={form.assigned_to || ""} onChange={(e) => setForm({ ...form, assigned_to: Number(e.target.value) })}>
              <option value="" disabled>{who.loading ? "Loading…" : "Choose"}</option>
              {who.data?.map((u) => <option key={u.id} value={u.id}>{u.name} · {u.open_tasks} open</option>)}
            </select></label>
          <label className="field"><span>Due date</span><input className="input" type="date" min={today()} value={form.due_on} onChange={(e) => setForm({ ...form, due_on: e.target.value })} />
            <small>Empty: {rules.due_days[block.band]} days ({block.band === "none" ? "routine" : block.band} priority)</small></label>
        </div>
        {who.data && !who.data.length && <div className="notice amber"><AlertTriangle size={16} /><div>No active workers. Add one (role Worker) under Settings → Users.</div></div>}
        <div className="form-grid">
          <label className="field"><span>Solution to apply (optional)</span>
            <select className="input" value={form.solution_code} onChange={(e) => setForm({ ...form, solution_code: e.target.value })}>
              <option value="">Inspection only</option>
              {Object.entries(SOLUTION_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select></label>
          <label className="field"><span>Solution details</span><input className="input" maxLength={2000} value={form.solution_detail} placeholder="Product, dose, rounds…" onChange={(e) => setForm({ ...form, solution_detail: e.target.value })} /></label>
        </div>
        <label className="field"><span>Instructions (optional)</span><textarea className="input" maxLength={2000} style={{ height: 70, paddingTop: 8 }} value={form.instructions} onChange={(e) => setForm({ ...form, instructions: e.target.value })} /></label>
        <div className="actions"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy || !form.assigned_to}>Raise inspection</button></div>
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------- field reports
function ReportLine({ r, action }: { r: Report; action?: ReactNode }) {
  return (
    <div style={{ display: "flex", gap: 12, alignItems: "flex-start", flexWrap: "wrap" }}>
      {r.has_photo && <AuthImg src={`/api/feature4/reports/${r.id}/photo`} alt="Report photo" className="m4-thumb" />}
      <div style={{ flex: "1 1 220px", minWidth: 0 }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <b>{human(r.category)}</b><span className={`badge ${r.severity === "high" ? "bad" : r.severity === "medium" ? "warn" : "info"}`}>{r.severity}</span>
          <StateBadge s={r.status} /><DataBadge c={r.data_class} />
        </div>
        <div className="small" style={{ marginTop: 3 }}>{r.description}</div>
        <div className="small muted">Block {r.block}{r.palm_tag && ` · palm ${r.palm_tag}`} · seen {fmtDate(r.observed_on)} · by {r.reported_by}{r.task_id && ` · inspection #${r.task_id}`}</div>
        {r.dismiss_reason && <div className="small muted">Dismissed: {r.dismiss_reason}</div>}
      </div>
      {action}
    </div>
  );
}

function Reports({ estateId, tick, manager, onChanged }: { estateId: number; tick: number; manager: boolean; onChanged(): void }) {
  const toast = useToast();
  const [f, setF] = useState("open");
  const { data, error, reload } = useLoad(() => api<Report[]>(`/api/feature4/reports?estate_id=${estateId}${f === "all" ? "" : `&status=${f}`}`), [estateId, f, tick]);
  const dismiss = async (r: Report) => {
    const reason = window.prompt(`Why dismiss this ${human(r.category)} report on ${r.block}?`);
    if (!reason || reason.trim().length < 3) return;
    try { await api(`/api/feature4/reports/${r.id}/dismiss`, { method: "POST", json: { reason } }); toast("Report dismissed"); reload(); onChanged(); }
    catch (e: any) { toast(e.message, true); }
  };
  return (
    <section className="card">
      <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}>
        <h3><MessageSquarePlus size={16} />Field reports</h3>
        <div className="seg" style={{ flexWrap: "wrap" }}>{["open", "linked", "resolved", "dismissed", "all"].map((k) =>
          <button key={k} className={f === k ? "on" : ""} onClick={() => setF(k)}>{k === "linked" ? "In inspection" : human(k)[0].toUpperCase() + human(k).slice(1)}</button>)}</div>
      </div>
      {error ? <ErrorBox msg={error} /> : !data ? <Spinner /> : !data.length ? <Empty title="No reports here">Workers file them with “Report an issue”.</Empty> :
        <div>{data.map((r) => (
          <div key={r.id} className="list-row" style={{ display: "block" }}>
            <ReportLine r={r} action={manager && r.status === "open" ? <button className="btn sm ghost" onClick={() => dismiss(r)}>Dismiss</button> : undefined} />
          </div>))}</div>}
    </section>
  );
}

/** Browser-native voice dictation (Web Speech API). No library; disabled with a tooltip where unsupported. */
function DictateButton({ target }: { target: RefObject<HTMLTextAreaElement | null> }) {
  const toast = useToast();
  const [on, setOn] = useState(false);
  const rec = useRef<any>(null);
  const SR = typeof window !== "undefined" ? ((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition) : undefined;
  useEffect(() => () => { try { rec.current?.abort(); } catch { /* ignore */ } }, []);
  if (!SR) return <button type="button" className="btn sm ghost" disabled title="Voice dictation is not supported in this browser - type the note instead" aria-label="Voice dictation unavailable"><MicOff size={14} />Dictate</button>;
  const toggle = () => {
    if (on) { rec.current?.stop(); return; }
    const r = new SR();
    r.lang = navigator.language || "en-US"; r.continuous = true; r.interimResults = false;
    r.onresult = (e: any) => {
      let txt = "";
      for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) txt += e.results[i][0].transcript;
      const el = target.current;
      if (el && txt.trim()) { el.value = `${el.value.trimEnd()}${el.value.trim() ? " " : ""}${txt.trim()}`.slice(0, el.maxLength > 0 ? el.maxLength : undefined); }
    };
    r.onerror = (e: any) => { if (e.error !== "aborted" && e.error !== "no-speech") toast(`Voice dictation: ${e.error === "not-allowed" ? "microphone permission denied" : e.error}`, true); };
    r.onend = () => setOn(false);
    rec.current = r;
    try { r.start(); setOn(true); } catch (err: any) { toast(`Voice dictation: ${err.message}`, true); }
  };
  return <button type="button" className={`btn sm ${on ? "primary" : ""}`} onClick={toggle} aria-pressed={on}
    title={on ? "Listening - click to stop" : "Dictate the note with your voice (appends to the text)"}><Mic size={14} />{on ? "Listening… stop" : "Dictate"}</button>;
}

function ReportModal({ blockId, onClose, onDone }: { blockId?: number | null; onClose(): void; onDone(): void }) {
  const { estate, estateId } = useEstate();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const desc = useRef<HTMLTextAreaElement>(null);
  const blocks = estate?.blocks ?? [];
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fd = new FormData(e.currentTarget); fd.set("estate_id", String(estateId));
    const ph = fd.get("photo"); if (ph instanceof File && !ph.name) fd.delete("photo");
    setBusy(true);
    try {
      const r = await api<Report>("/api/feature4/reports", { method: "POST", body: fd });
      toast(r.status === "linked" ? `Report added to inspection #${r.task_id}` : "Report filed: it now counts in the priority queue"); onDone();
    } catch (err: any) { toast(err.message, true); } finally { setBusy(false); }
  };
  return (
    <Modal title={`Report an issue${estate ? ` · ${estate.name}` : ""}`} onClose={onClose}>
      {!blocks.length ? <Empty title="This estate has no blocks yet">Add blocks under Settings → Estates.</Empty> :
        <form onSubmit={submit} className="grid" style={{ gap: 12 }}>
          <div className="form-grid">
            <label className="field"><span>Block</span><select className="input" name="block_id" required defaultValue={blockId ?? undefined}>{blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select></label>
            <label className="field"><span>Palm tag (optional)</span><input className="input" name="palm_tag" maxLength={64} /></label>
            <label className="field"><span>What kind of issue</span><select className="input" name="category" required defaultValue="">
              <option value="" disabled>Choose</option>{CATEGORIES.map((c) => <option key={c} value={c}>{human(c)}</option>)}</select></label>
            <label className="field"><span>How serious</span><select className="input" name="severity" required defaultValue="medium">
              <option value="low">Low: worth a look</option><option value="medium">Medium: affects several palms</option><option value="high">High: spreading or severe</option></select></label>
            <label className="field"><span>Seen on</span><input className="input" type="date" name="observed_on" required defaultValue={today()} max={today()} /></label>
          </div>
          <div className="field"><span style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}><label htmlFor="m4-report-desc">What did you see?</label><DictateButton target={desc} /></span>
            <textarea ref={desc} id="m4-report-desc" className="input" name="description" required minLength={3} maxLength={2000} style={{ height: 80, paddingTop: 8 }} /></div>
          <label className="field"><span>Photo (optional, JPG / PNG)</span><input className="input" type="file" name="photo" accept="image/jpeg,image/png" capture="environment" style={{ paddingTop: 7 }} /></label>
          <div className="actions"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy}>Submit report</button></div>
        </form>}
    </Modal>
  );
}

// ---------------------------------------------------------------- rules & hit rate
function NumField({ label, value, on, hint, disabled }: { label: string; value: number; on(v: number): void; hint?: string; disabled: boolean }) {
  return <label className="field"><span>{label}</span><input className="input" type="number" min={0} disabled={disabled} value={value}
    onChange={(e) => on(e.target.value === "" ? 0 : Number(e.target.value))} />{hint && <small>{hint}</small>}</label>;
}
function RulesTab({ manager, hit, onSaved }: { manager: boolean; hit: HitRate | null; onSaved(): void }) {
  const toast = useToast();
  const { data, error, setData } = useLoad(() => api<{ rules: Rules; defaults: Rules; meta: { customised: boolean; updated_at: string | null; updated_by: string | null };
    signals: Record<string, { module: number; label: string }> }>("/api/feature4/rules"), []);
  const [draft, setDraft] = useState<Rules | null>(null);
  const [busy, setBusy] = useState(false);
  if (error) return <ErrorBox msg={error} />;
  if (!data) return <Spinner />;
  const r = draft ?? data.rules;
  const save = async (reset = false) => {
    setBusy(true);
    try {
      const res = await api<typeof data>("/api/feature4/rules", reset ? { method: "DELETE" } : { method: "PUT", json: { rules: r } });
      setData(res); setDraft(null); toast(reset ? "Rules reset to defaults" : "Rules saved"); onSaved();
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <div className="grid g-main" style={{ alignItems: "start" }}>
      <section className="card">
        <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}><h3><Settings2 size={16} />Priority rules</h3>
          <span className="sub">{data.meta.customised ? `customised by ${data.meta.updated_by ?? "–"} on ${fmtDate(data.meta.updated_at)}` : "defaults"}</span></div>
        <div className="card-body grid" style={{ gap: 16 }}>
          {!manager && <div className="notice"><Info size={16} /><div>Only a manager or admin can change these. Every change is recorded in the audit log.</div></div>}
          <div className="form-grid">
            {Object.entries(data.signals).map(([k, sg]) => (
              <NumField disabled={!manager} key={k} label={`${sg.label} (M${sg.module})`} value={r.points[k] ?? 0} hint={`default ${data.defaults.points[k]}`}
                on={(v) => setDraft({ ...r, points: { ...r.points, [k]: v } })} />))}
          </div>
          <div className="form-grid">
            <NumField disabled={!manager} label="Field-report points cap per block" value={r.report_points_cap} on={(v) => setDraft({ ...r, report_points_cap: v })} />
            <NumField disabled={!manager} label="High band from score" value={r.bands.high} on={(v) => setDraft({ ...r, bands: { ...r.bands, high: v } })} />
            <NumField disabled={!manager} label="Medium band from score" value={r.bands.medium} on={(v) => setDraft({ ...r, bands: { ...r.bands, medium: v } })} />
            <NumField disabled={!manager} label="Treatment follow-up from (days)" value={r.followup_min_days} on={(v) => setDraft({ ...r, followup_min_days: v })} />
            <NumField disabled={!manager} label="Treatment follow-up until (days)" value={r.followup_max_days} on={(v) => setDraft({ ...r, followup_max_days: v })} />
            <NumField disabled={!manager} label="Cool-down after verified inspection (days)" value={r.cooldown_days} on={(v) => setDraft({ ...r, cooldown_days: v })}
              hint="Module 1–2 evidence is not counted again during this time; new field reports still are." />
            {(["high", "medium", "low", "none"] as Band[]).map((b) => (
              <NumField disabled={!manager} key={b} label={`Default due · ${b === "none" ? "routine" : b} (days)`} value={r.due_days[b]} on={(v) => setDraft({ ...r, due_days: { ...r.due_days, [b]: v } })} />))}
          </div>
          {manager && <div className="actions">
            <button className="btn ghost" disabled={busy || !data.meta.customised} onClick={() => save(true)}>Reset to defaults</button>
            <button className="btn" disabled={busy || !draft} onClick={() => setDraft(null)}>Discard</button>
            <button className="btn primary" disabled={busy || !draft} onClick={() => save()}>Save rules</button>
          </div>}
        </div>
      </section>
      <section className="card">
        <div className="card-head"><h3><ShieldCheck size={16} />Hit rate (measured)</h3></div>
        <div className="card-body grid" style={{ gap: 12 }}>
          {!hit || !hit.judged ? <Empty title="No verified inspections yet">Once inspections are verified, this shows how often each kind of evidence led to a confirmed issue.</Empty> : <>
            <div><b className="num" style={{ fontSize: 26 }}>{pctTxt(hit.rate)}</b> <span className="small muted">issue confirmed in {hit.confirmed} of {hit.judged} verified inspections{hit.could_not_access ? ` (${hit.could_not_access} could not access, excluded)` : ""}</span></div>
            {hit.judged < 10 && <div className="notice amber"><AlertTriangle size={16} /><div>Fewer than 10 verified inspections: too few to judge any signal yet.</div></div>}
            <div className="table-wrap"><table className="t">
              <thead><tr><th>Evidence that raised the task</th><th className="num">Inspections</th><th className="num">Confirmed</th><th className="num">Rate</th></tr></thead>
              <tbody>{hit.by_signal.map((x) => <tr key={x.key}><td>{x.label} <span className="small muted">M{x.module}</span></td><td className="num">{x.n}</td><td className="num">{x.confirmed}</td><td className="num">{pctTxt(x.rate)}</td></tr>)}
                {!hit.by_signal.length && <tr><td colSpan={4} className="small muted">Verified inspections so far were routine (no evidence).</td></tr>}</tbody>
            </table></div>
          </>}
          <div className="small muted">{hit?.note}</div>
        </div>
      </section>
    </div>
  );
}
