import { useState } from "react";
import { Plus, Users as UsersIcon } from "lucide-react";
import { api, type Role, type Team, type User, ROLE_SCOPE, TEAMS, TEAM_LABEL, TEAM_SCOPE, roleLabel } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, ErrorBox, Modal, PageHead, Spinner, initials } from "../../ui";

const BADGE: Record<string, string> = { admin: "brand", manager: "warn", agronomist: "good", worker: "info" };
const ORDER: Role[] = ["worker", "agronomist", "manager", "admin"];
const TEAM_BADGE: Record<Team, string> = { pollination: "info", nutrition: "warn", field_health: "good", general: "" };

export default function Users() {
  const toast = useToast();
  const { user: me } = useAuth();
  const { data, error, reload } = useLoad(() => api<User[]>("/api/users"), []);
  const [open, setOpen] = useState(false); const [f, setF] = useState({ u: "", n: "", p: "", r: "worker" as Role, t: "general" as Team });
  if (error) return <ErrorBox msg={error} />;
  const toggleActive = async (u: User) => {
    try {
      await api(`/api/users/${u.id}`, { method: "PATCH", json: { active: !u.active } });
      toast(u.active ? "User disabled" : "User enabled"); reload();
    } catch (x: any) { toast(x.message, true); }
  };
  const setTeam = async (u: User, team: string) => {
    try {
      await api(`/api/users/${u.id}`, { method: "PATCH", json: { team } });
      toast(team ? `${u.full_name || u.username} moved to the ${TEAM_LABEL[team as Team]}` : "Team cleared"); reload();
    } catch (x: any) { toast(x.message, true); }
  };
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><UsersIcon size={14} />Settings</>} title="Users"
        actions={<button className="btn primary" onClick={() => { setF({ u: "", n: "", p: "", r: "worker" as Role, t: "general" as Team }); setOpen(true); }}><Plus size={16} />Add user</button>} />
      <Card pad={false}>{!data ? <Spinner /> : (
        <div className="table-wrap"><table className="t"><thead><tr><th>User</th><th>Role</th><th>Worker team</th><th>Access</th><th>Status</th><th /></tr></thead>
          <tbody>{data.map((u) => (
            <tr key={u.id}><td><div className="cell-main"><div className="avatar">{initials(u.full_name || u.username)}</div><div><b>{u.full_name || u.username}</b><span>{u.username}</span></div></div></td>
              <td><span className={`badge ${BADGE[u.role] ?? ""}`}>{roleLabel(u.role)}</span></td>
              <td>{u.role === "worker" ? <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                {u.team ? <span className={`badge ${TEAM_BADGE[u.team] ?? ""}`} data-testid="team-badge">{TEAM_LABEL[u.team]}</span> : <span className="badge outline">No team</span>}
                <select className="select" style={{ height: 30, fontSize: 12.5, width: "auto" }} aria-label={`Team for ${u.username}`} value={u.team ?? ""}
                  onChange={(e) => setTeam(u, e.target.value)} data-testid="team-select">
                  <option value="">No team</option>{TEAMS.map((t) => <option key={t} value={t}>{TEAM_LABEL[t]}</option>)}</select></div>
                : <span className="muted small">–</span>}</td>
              <td className="muted">{u.role === "worker" && u.team ? TEAM_SCOPE[u.team] : ROLE_SCOPE[u.role] ?? ""}</td>
              <td>{u.active ? <span className="badge good"><span className="dot" />Active</span> : <span className="badge">Disabled</span>}</td>
              <td>{me?.id !== u.id && <button className="btn ghost sm" onClick={() => toggleActive(u)}>{u.active ? "Disable" : "Enable"}</button>}</td></tr>))}</tbody></table></div>
      )}</Card>
      {open && <Modal title="Add user" onClose={() => setOpen(false)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={async (e) => { e.preventDefault();
          try { await api("/api/users", { method: "POST", json: { username: f.u, full_name: f.n, password: f.p, role: f.r, ...(f.r === "worker" ? { team: f.t } : {}) } }); toast("User added"); setOpen(false); reload(); }
          catch (x: any) { toast(x.message, true); } }}>
          <div className="form-grid">
            <label className="field"><span>Username</span><input className="input" required pattern="[A-Za-z0-9_.\-]{3,64}" value={f.u} onChange={(e) => setF({ ...f, u: e.target.value })} /><small>3–64 chars (letters, numbers, . _ -)</small></label>
            <label className="field"><span>Full name</span><input className="input" value={f.n} onChange={(e) => setF({ ...f, n: e.target.value })} /></label>
            <label className="field"><span>Password</span><input className="input" type="password" minLength={10} required autoComplete="new-password" value={f.p} onChange={(e) => setF({ ...f, p: e.target.value })} /><small>Min 10 characters</small></label>
            <label className="field"><span>Role</span><select className="select" value={f.r} onChange={(e) => setF({ ...f, r: e.target.value as Role })} data-testid="user-role">
              {ORDER.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}</select><small>{ROLE_SCOPE[f.r]}</small></label>
            {f.r === "worker" && <label className="field"><span>Worker team</span><select className="select" value={f.t} onChange={(e) => setF({ ...f, t: e.target.value as Team })} data-testid="user-team">
              {TEAMS.map((t) => <option key={t} value={t}>{TEAM_LABEL[t]}</option>)}</select><small>{TEAM_SCOPE[f.t]}</small></label>}
          </div>
          <div className="actions"><button className="btn primary">Create user</button></div>
        </form></Modal>}
    </div>
  );
}
