import { useState } from "react";
import { Plus, Users as UsersIcon } from "lucide-react";
import { api, type User } from "../../api";
import { useLoad, useToast } from "../../state";
import { Card, ErrorBox, Modal, PageHead, Spinner, initials } from "../../ui";

const ROLE: Record<string, [string, string]> = {
  admin: ["brand", "Full access, estates, users, exports"], field: ["info", "Upload captures, record census"], agronomist: ["warn", "Review detections, record census"],
};

export default function Users() {
  const toast = useToast();
  const { data, error, reload } = useLoad(() => api<User[]>("/api/users"), []);
  const [open, setOpen] = useState(false); const [f, setF] = useState({ u: "", n: "", p: "", r: "field" });
  if (error) return <ErrorBox msg={error} />;
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><UsersIcon size={14} />Settings</>} title="Users" sub="Who can use the platform and what they can do."
        actions={<button className="btn primary" onClick={() => setOpen(true)}><Plus size={16} />Add user</button>} />
      <Card pad={false}>{!data ? <Spinner /> : (
        <div className="table-wrap"><table className="t"><thead><tr><th>User</th><th>Role</th><th>Can</th><th>Status</th></tr></thead>
          <tbody>{data.map((u) => (
            <tr key={u.id}><td><div className="cell-main"><div className="avatar">{initials(u.full_name || u.username)}</div><div><b>{u.full_name || u.username}</b><span>{u.username}</span></div></div></td>
              <td><span className={`badge ${ROLE[u.role]?.[0]}`} style={{ textTransform: "capitalize" }}>{u.role}</span></td>
              <td className="muted">{ROLE[u.role]?.[1]}</td><td>{u.active ? <span className="badge good"><span className="dot" />Active</span> : <span className="badge">Disabled</span>}</td></tr>))}</tbody></table></div>
      )}</Card>
      {open && <Modal title="Add user" onClose={() => setOpen(false)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={async (e) => { e.preventDefault();
          try { await api("/api/users", { method: "POST", json: { username: f.u, full_name: f.n, password: f.p, role: f.r } }); toast("User added"); setOpen(false); reload(); }
          catch (x: any) { toast(x.message, true); } }}>
          <div className="form-grid">
            <label className="field"><span>Username</span><input className="input" required pattern="[A-Za-z0-9_.\-]{3,64}" onChange={(e) => setF({ ...f, u: e.target.value })} /><small>3–64 letters, numbers, . _ -</small></label>
            <label className="field"><span>Full name</span><input className="input" onChange={(e) => setF({ ...f, n: e.target.value })} /></label>
            <label className="field"><span>Password</span><input className="input" type="password" minLength={10} required autoComplete="new-password" onChange={(e) => setF({ ...f, p: e.target.value })} /><small>At least 10 characters</small></label>
            <label className="field"><span>Role</span><select className="select" value={f.r} onChange={(e) => setF({ ...f, r: e.target.value })}>
              <option value="field">Field staff</option><option value="agronomist">Agronomist</option><option value="admin">Administrator</option></select></label>
          </div>
          <div className="actions"><button className="btn primary">Create user</button></div>
        </form></Modal>}
    </div>
  );
}
