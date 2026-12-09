import { Link } from "react-router-dom";
import { AlertTriangle } from "lucide-react";
import { api, TEAM_LABEL, type Team } from "./api";
import { useAuth, useLoad } from "./state";

export interface Assignee { id: number; name: string; role: string; team: Team | null; team_label: string | null; open_tasks: number }

/** "Assign to worker" select. With a team, the server returns ONLY that team's active workers. */
export function WorkerPicker({ estateId, team, value, onChange }: { estateId: number | null; team?: Team | null; value: number; onChange(id: number): void }) {
  const { can } = useAuth();
  const q = team ? `&team=${team}` : "";
  const who = useLoad(() => api<Assignee[]>(`/api/feature4/assignees?estate_id=${estateId}${q}`), [estateId, team]);
  const list = who.data ?? [];
  return (
    <div className="grid" style={{ gap: 8 }}>
      <label className="field"><span>Assign to worker{team ? ` · ${TEAM_LABEL[team]}` : ""}</span>
        <select className="input" required value={value || ""} onChange={(e) => onChange(Number(e.target.value))} data-testid="assign-worker">
          <option value="" disabled>{who.loading ? "Loading…" : list.length ? "Choose" : "No workers in this team"}</option>
          {list.map((u) => <option key={u.id} value={u.id}>{u.name}{!team && u.team_label ? ` · ${u.team_label}` : ""} · {u.open_tasks} open</option>)}
        </select></label>
      {who.data && !list.length && <div className="notice amber" data-testid="no-team-workers"><AlertTriangle size={16} /><div className="small">
        {team ? <>No active workers in the <b>{TEAM_LABEL[team]}</b> yet.</> : <>No active workers yet.</>}{" "}
        {can("admin") ? <Link to="/settings/users">Add or move a worker in Settings → Users</Link> : "Ask an admin to add one under Settings → Users."}
      </div></div>}
    </div>
  );
}
