import { useState } from "react";
import { Plus, Users as UsersIcon } from "lucide-react";
import { api, type User, roleLabel } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, ErrorBox, Modal, PageHead, Spinner, initials } from "../../ui";

const ROLE: Record<string, [string, string]> = {
  admin: ["brand", "Full access: settings, users, models, all modules"], field: ["info", "Worker: assigned tasks, captures, field record"],
  agronomist: ["warn", "Manager: insights, solutions, assigns & verifies"],
};

export default function Users() {
  const toast = useToast();
  const { user: me } = useAuth();
  const { data, error, reload } = useLoad(() => api<User[]>("/api/users"), []);
  const [open, setOpen] = useState(false); const [f, setF] = useState({ u: "", n: "", p: "", r: "field" });
  if (error) return <ErrorBox msg={error} />;
  const toggleActive = async (u: User) => {
    try {
      await api(`/api/users/${u.id}`, { method: "PATCH", json: { active: !u.active } });
      toast(u.active ? "User disabled" : "User enabled"); reload();
    } catch (x: any) { toast(x.message, true); }
  };
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><UsersIcon size={14} />Settings</>} title="Users"
        actions={<button className="btn primary" onClick={() => { setF({ u: "", n: "", p: "", r: "field" }); setOpen(true); }}><Plus size={16} />Add user</button>} />
      <Card pad={false}>{!data ? <Spinner /> : (
        <div className="table-wrap"><table className="t"><thead><tr><th>User</th><th>Role</th><th>Access</th><th>Status</th><th /></tr></thead>
          <tbody>{data.map((u) => (
            <tr key={u.id}><td><div className="cell-main"><div className="avatar">{initials(u.full_name || u.username)}</div><div><b>{u.full_name || u.username}</b><span>{u.username}</span></div></div></td>
              <td><span className={`badge ${ROLE[u.role]?.[0]}`} >{roleLabel(u.role)}</span></td>
              <td className="muted">{ROLE[u.role]?.[1]}</td>
              <td>{u.active ? <span className="badge good"><span className="dot" />Active</span> : <span className="badge">Disabled</span>}</td>
              <td>{me?.id !== u.id && <button className="btn ghost sm" onClick={() => toggleActive(u)}>{u.active ? "Disable" : "Enable"}</button>}</td></tr>))}</tbody></table></div>
      )}</Card>
      {open && <Modal title="Add user" onClose={() => setOpen(false)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={async (e) => { e.preventDefault();
          try { await api("/api/users", { method: "POST", json: { username: f.u, full_name: f.n, password: f.p, role: f.r } }); toast("User added"); setOpen(false); reload(); }
          catch (x: any) { toast(x.message, true); } }}>
          <div className="form-grid">
            <label className="field"><span>Username</span><input className="input" required pattern="[A-Za-z0-9_.\-]{3,64}" value={f.u} onChange={(e) => setF({ ...f, u: e.target.value })} /><small>3–64 chars (letters, numbers, . _ -)</small></label>
            <label className="field"><span>Full name</span><input className="input" value={f.n} onChange={(e) => setF({ ...f, n: e.target.value })} /></label>
            <label className="field"><span>Password</span><input className="input" type="password" minLength={10} required autoComplete="new-password" value={f.p} onChange={(e) => setF({ ...f, p: e.target.value })} /><small>Min 10 characters</small></label>
            <label className="field"><span>Role</span><select className="select" value={f.r} onChange={(e) => setF({ ...f, r: e.target.value })}>
              <option value="field">Worker</option><option value="agronomist">Manager</option><option value="admin">Admin</option></select></label>
          </div>
          <div className="actions"><button className="btn primary">Create user</button></div>
        </form></Modal>}
    </div>
  );
}
