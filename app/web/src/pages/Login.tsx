import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { BriefcaseBusiness, FlaskConical, HardHat, Loader2, ShieldCheck, Sprout, UserCog } from "lucide-react";
import { api, type Role, ROLE_LABEL } from "../api";
import { useAuth } from "../state";

const PORTALS: { role: Role; icon: React.ReactNode; tag?: string; scope: string }[] = [
  { role: "admin", icon: <UserCog size={18} />, scope: "Full platform control" },
  { role: "manager", icon: <BriefcaseBusiness size={18} />, scope: "Runs the plantation" },
  { role: "agronomist", icon: <FlaskConical size={18} />, tag: "Plant & Flower Expert", scope: "Agronomy expert review" },
  { role: "worker", icon: <HardHat size={18} />, scope: "In the field" },
];

export default function Login() {
  const { user, login, setupFirstAdmin } = useAuth();
  const [u, setU] = useState(""); const [p, setP] = useState(""); const [n, setN] = useState(""); const [p2, setP2] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const [setup, setSetup] = useState<boolean | null>(null);
  const [portal, setPortal] = useState<Role>("manager");
  useEffect(() => { api<{ needs_setup: boolean }>("/api/setup/status").then((r) => setSetup(r.needs_setup)).catch(() => setSetup(false)); }, []);
  if (user) return <Navigate to="/" replace />;
  const choose = (r: Role) => { setPortal(r); setErr(null); };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    if (setup) {
      if (p.length < 10) return setErr("Password must be at least 10 characters");
      if (p !== p2) return setErr("The two passwords do not match");
    }
    setBusy(true);
    try { setup ? await setupFirstAdmin(u.trim(), n.trim(), p) : await login(u.trim(), p, portal); }
    catch (x: any) { setErr(x.message); setBusy(false); }
  };
  return (
    <div className="login">
      <div className="login-art">
        <div className="brand"><span className="brand-mark"><Sprout size={18} /></span><span className="brand-name">AgriNexa<small>Plantation Intelligence</small></span></div>
        <h2>Plantation intelligence for <em>oil palm estates.</em></h2>
        <div>
          <div className="login-portals-head">Four portals, one sign-in</div>
          <div className="login-portals" data-testid="portal-grid">
            {PORTALS.map((x) => (
              <button type="button" key={x.role} className={`portal${portal === x.role ? " on" : ""}`} onClick={() => choose(x.role)} disabled={!!setup}>
                <span className={`portal-ic r-${x.role}`}>{x.icon}</span>
                <span className="portal-txt"><b>{ROLE_LABEL[x.role]}</b>{x.tag && <em>{x.tag}</em>}<span>{x.scope}</span></span>
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="login-form">
        {setup === null ? <Loader2 className="spin" /> : (
          <form onSubmit={submit} className="login-card">
            <div className="brand login-mobile-brand"><span className="brand-mark"><Sprout size={18} /></span><span className="brand-name">AgriNexa<small>Plantation Intelligence</small></span></div>
            {setup ? <div><span className="badge brand"><ShieldCheck size={13} />First-time setup</span>
              <h1>Create administrator</h1><p className="muted small">This account manages users, estates and AI models. The screen appears only once.</p></div>
              : <h1>Sign in</h1>}
            {!setup && (
              <div className="role-pills" role="tablist" aria-label="Portal" data-testid="role-pills">
                {PORTALS.map((x) => (
                  <button type="button" role="tab" aria-selected={portal === x.role} key={x.role} className={portal === x.role ? "on" : ""} onClick={() => choose(x.role)}>
                    {ROLE_LABEL[x.role]}
                  </button>
                ))}
              </div>
            )}
            <label className="field"><span>Username</span><input className="input" name="u" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} required autoFocus
              {...(setup ? { pattern: "[A-Za-z0-9_.\\-]{3,64}", title: "3–64 letters, numbers, . _ -" } : {})} /></label>
            {setup && <label className="field"><span>Full name</span><input className="input" value={n} onChange={(e) => setN(e.target.value)} maxLength={128} /></label>}
            <label className="field"><span>Password</span><input className="input" name="p" type="password" autoComplete={setup ? "new-password" : "current-password"} value={p} onChange={(e) => setP(e.target.value)} required />
              {setup && <small>At least 10 characters</small>}</label>
            {setup && <label className="field"><span>Repeat password</span><input className="input" type="password" autoComplete="new-password" value={p2} onChange={(e) => setP2(e.target.value)} required /></label>}
            {err && <div className="notice amber" role="alert" data-testid="login-error">{err}</div>}
            <button className="btn primary lg" disabled={busy}>{busy && <Loader2 size={16} className="spin" />}{setup ? "Create administrator" : `Sign in to ${ROLE_LABEL[portal]} portal`}</button>
          </form>
        )}
      </div>
    </div>
  );
}
