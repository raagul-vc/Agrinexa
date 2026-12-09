import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { CalendarDays, Camera, ClipboardCheck, ListChecks, MapPin, Play, Sprout } from "lucide-react";
import { api } from "../api";
import { useAuth, useEstate, useLoad, useToast } from "../state";
import { Empty, ErrorBox, PageHead, Spinner, fmtDate, human } from "../ui";
import { SOLUTION_LABEL, TaskModal, type Task } from "./inspection/InspectionDashboard";

type MyTask = Task & { estate_name: string };

/** Worker home: only the blocks to inspect, the solution to apply, a capture shortcut and the field record form. */
export default function MyTasks() {
  const { user } = useAuth();
  const { estates, setEstateId } = useEstate();
  const toast = useToast(); const nav = useNavigate();
  const [open, setOpen] = useState<number | null>(null);
  const { data, error, reload } = useLoad(async () => {
    const lists = await Promise.all(estates.map((e) => api<Task[]>(`/api/feature4/tasks?estate_id=${e.id}&mine=true`)
      .then((ts) => ts.map((t) => ({ ...t, estate_name: e.name })))));
    return lists.flat();
  }, [estates.map((e) => e.id).join(",")]);
  if (error) return <ErrorBox msg={error} />;
  if (!data) return <Spinner />;
  const active = data.filter((t) => t.status === "open" || t.status === "in_progress")
    .sort((a, b) => a.due_on.localeCompare(b.due_on));
  const done = data.filter((t) => t.status === "completed" || t.status === "verified").slice(0, 10);
  const start = async (t: MyTask) => {
    try { await api(`/api/feature4/tasks/${t.id}/start`, { method: "POST", json: {} }); toast("Started"); reload(); }
    catch (e: any) { toast(e.message, true); }
  };
  const capture = (t: MyTask) => { setEstateId(t.estate_id); nav(`/pollination/capture?block=${t.block_id}`); };

  return (
    <div className="grid" style={{ gap: 18, maxWidth: 900 }}>
      <PageHead eyebrow={<><ListChecks size={14} /> Worker</>} title="My assigned inspections & tasks"
        sub={`Hello ${user?.full_name || user?.username}. Go to the block, apply the solution, take a photo, then fill in the field record.`} />
      {!active.length && <Empty title="No open tasks">Your manager has not assigned anything new.</Empty>}
      {active.map((t) => (
        <section key={t.id} className="card card-pad" data-testid="my-task" style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <h3 style={{ margin: 0, fontSize: 20 }}><MapPin size={17} /> Block {t.block}</h3>
            <span className="muted small">{t.estate_name}</span>
            <span className={`badge ${t.overdue ? "bad" : "info"}`}><CalendarDays size={12} /> due {fmtDate(t.due_on)}{t.overdue ? " · overdue" : ""}</span>
            <span className="badge outline">{human(t.status)}</span>
          </div>
          <div className="notice"><Sprout size={16} /><div>
            <b>{t.solution_code ? SOLUTION_LABEL[t.solution_code] ?? human(t.solution_code) : "Inspect the block"}</b>
            {t.solution_detail && <div className="small">{t.solution_detail}</div>}
            {t.instructions && <div className="small"><b>Instructions:</b> {t.instructions}</div>}
          </div></div>
          <div className="actions" style={{ justifyContent: "flex-start", flexWrap: "wrap" }}>
            {t.status === "open" && <button className="btn" onClick={() => start(t)}><Play size={15} />Start</button>}
            <button className="btn" onClick={() => capture(t)}><Camera size={15} />Upload photo / capture</button>
            <button className="btn primary" onClick={() => setOpen(t.id)} data-testid="fill-record"><ClipboardCheck size={15} />Fill field record</button>
          </div>
        </section>))}
      {done.length > 0 && (
        <section className="card">
          <div className="card-head"><h3>Submitted</h3></div>
          <div>{done.map((t) => (
            <button key={t.id} className="list-row" style={{ width: "100%", background: "none", border: 0, textAlign: "left", cursor: "pointer" }} onClick={() => setOpen(t.id)}>
              <b>Block {t.block}</b><span className="muted small">{t.estate_name}</span>
              <span className="badge outline">{human(t.outcome ?? "")}</span>
              <span className={`badge ${t.status === "verified" ? "good" : "warn"}`} style={{ marginLeft: "auto" }}>{t.status === "verified" ? "Verified" : "Awaiting verification"}</span>
            </button>))}</div>
        </section>)}
      {open != null && <TaskModal id={open} onClose={() => setOpen(null)} onChanged={reload} />}
    </div>
  );
}
