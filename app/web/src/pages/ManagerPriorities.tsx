import { Link } from "react-router-dom";
import { AlertTriangle, ClipboardList, FlaskConical, MessageCircleQuestion, ScanSearch, Target } from "lucide-react";
import { api } from "../api";
import { useEstate, useLoad } from "../state";
import { Card, Empty, ErrorBox, Kpi, PageHead, Spinner, fmtDate } from "../ui";
import { ConsultStatus, type Consultation } from "./expert/Consult";

interface ToAssign { block_id: number; block: string; severity: "high" | "medium"; primary_issue: string; teams: string[] }
interface Task { id: number; block: string; status: string; due_on: string; overdue: boolean; assignee: string | null; team_label: string | null }
interface Report { id: number; block: string; block_id: number; category: string; severity: string; observed_on: string; reported_by: string }
interface Prio { to_assign: ToAssign[]; tasks: Task[]; reports: Report[]; consultations: Consultation[];
  counts: { to_assign: number; high: number; tasks: number; overdue: number; awaiting_verify: number; reports: number; answered: number } }

const STATE: Record<string, [string, string]> = { open: ["info", "Open"], in_progress: ["warn", "In progress"], completed: ["brand", "Awaiting verify"] };

/** Manager landing page: what needs a decision today. Full modules stay in the Modules menu. */
export default function ManagerPriorities() {
  const { estate, estateId } = useEstate();
  const { data, error } = useLoad(() => (estateId ? api<Prio>(`/api/manager/priorities?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  if (error) return <ErrorBox msg={error} />;
  if (!estateId) return <Card><Empty title="No estate yet" /></Card>;
  if (!data) return <Spinner label="Loading priorities" />;
  const c = data.counts;
  return (
    <div className="grid" style={{ gap: 18 }} data-testid="manager-priorities">
      <PageHead eyebrow={<><Target size={14} />Manager</>} title="Today's Priorities" sub={estate?.name} />
      <div className="grid g-4">
        <Kpi icon={<FlaskConical size={18} />} label="Blocks to assign" value={c.to_assign} hint={`${c.high} high risk`} tone={c.high ? "red" : ""} />
        <Kpi icon={<ClipboardList size={18} />} label="Active tasks" value={c.tasks} hint={`${c.overdue} overdue · ${c.awaiting_verify} to verify`} tone={c.overdue ? "amber" : ""} />
        <Kpi icon={<AlertTriangle size={18} />} label="Open field reports" value={c.reports} tone={c.reports ? "amber" : ""} />
        <Kpi icon={<MessageCircleQuestion size={18} />} label="Agronomist replies" value={c.answered} hint="last 30 days" tone="blue" />
      </div>

      <Card title="Block plans waiting for a team" sub="High and medium risk blocks with no active task – open a block to assign" icon={<FlaskConical size={16} />}>
        {!data.to_assign.length ? <span className="muted small">Every risky block already has a task.</span> :
          <div className="prio-list" data-testid="prio-assign">{data.to_assign.map((b) => (
            <Link key={b.block_id} to={`/simulator?block_id=${b.block_id}`} className="prio-item">
              <span className={`sev ${b.severity}`}>{b.severity.toUpperCase()}</span><b>Block {b.block}</b>
              <span className="muted small">{b.primary_issue}</span><span className="muted small" style={{ marginLeft: "auto" }}>{b.teams.join(" · ")}</span>
            </Link>))}</div>}
      </Card>

      <div className="grid g-2">
        <Card title="Agronomist questions" sub="Your 'Ask Agronomist' requests from Block Solutions" icon={<MessageCircleQuestion size={16} />}>
          {!data.consultations.length ? <span className="muted small">No questions yet. Use “Ask Agronomist” on a block solution when unsure.</span> :
            <div className="grid" style={{ gap: 8 }} data-testid="prio-consults">{data.consultations.slice(0, 10).map((x) => <ConsultStatus key={x.id} c={x} />)}</div>}
        </Card>
        <Card title="Active inspections" sub="Module 4 tasks in the field" icon={<ScanSearch size={16} />} right={<Link to="/inspection" className="btn ghost sm">Open M4</Link>}>
          {!data.tasks.length ? <span className="muted small">No active tasks.</span> :
            <table className="table small"><tbody>{data.tasks.slice(0, 12).map((t) => (
              <tr key={t.id}><td><b>#{t.id} · {t.block}</b></td><td>{t.team_label ?? "–"}</td><td>{t.assignee ?? "–"}</td>
                <td><span className={`badge ${STATE[t.status]?.[0] ?? ""}`}>{STATE[t.status]?.[1] ?? t.status}</span></td>
                <td className={t.overdue ? "" : "muted"} style={t.overdue ? { color: "var(--bad)" } : undefined}>{fmtDate(t.due_on)}</td></tr>))}</tbody></table>}
        </Card>
      </div>

      <Card title="Open field reports" sub="Problems workers reported that are not linked to a task yet" icon={<AlertTriangle size={16} />}>
        {!data.reports.length ? <span className="muted small">No open reports.</span> :
          <div className="prio-list">{data.reports.slice(0, 12).map((r) => (
            <Link key={r.id} to="/inspection" className="prio-item"><span className={`badge ${r.severity === "high" ? "bad" : r.severity === "medium" ? "warn" : ""}`}>{r.severity}</span>
              <b>Block {r.block}</b><span className="muted small">{r.category.replace(/_/g, " ")} · {fmtDate(r.observed_on)} · {r.reported_by}</span></Link>))}</div>}
      </Card>
    </div>
  );
}
