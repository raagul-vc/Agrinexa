import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { BriefcaseBusiness, Camera, ClipboardCheck, FlaskConical, Leaf, Loader2, ShieldCheck, Sprout, Telescope, UserCog, HardHat } from "lucide-react";
import { api, type Role, ROLE_LABEL } from "../api";
import { useAuth } from "../state";

const MODULES = [
  { n: 1, icon: <Camera size={16} />, title: "Field Vision", text: "Cameras & Meta glasses detect female / male flowers" },
  { n: 2, icon: <Leaf size={16} />, title: "Field Environment & Nutrition", text: "Rain, leaf DRIS, soil and yield per block" },
  { n: 3, icon: <Telescope size={16} />, title: "Solutions & Impact Simulator", text: "What to do in each block, and its yield impact" },
  { n: 4, icon: <ClipboardCheck size={16} />, title: "Inspection & Field Record", text: "Assign, execute, record and verify in the field" },
];

const PORTALS: { role: Role; icon: React.ReactNode; tag?: string; scope: string; access: string[] }[] = [
  { role: "admin", icon: <UserCog size={18} />, scope: "Full platform control",
    access: ["Users, estates & blocks", "AI models & retraining", "Uploads, cameras & every module"] },
  { role: "manager", icon: <BriefcaseBusiness size={18} />, scope: "Runs the plantation",
    access: ["Reviews M1–M3 block solutions", "Assigns inspections to workers", "Verifies results, logs treatments"] },
  { role: "agronomist", icon: <FlaskConical size={18} />, tag: "Plant & Flower Expert", scope: "Agronomy expert review",
    access: ["Verifies AI flower crops (M1 review)", "Leaf / soil DRIS nutrition & thresholds", "Second-person verification"] },
  { role: "worker", icon: <HardHat size={18} />, scope: "In the field",
    access: ["My assigned inspections & tasks", "Camera / Meta-glasses capture, census", "Post-inspection action & outcome"] },
];

export default function Login() {
  const { user, login, setupFirstAdmin } = useAuth();
  const [u, setU] = useState(""); const [p, setP] = useState(""); const [n, setN] = useState(""); const [p2, setP2] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const [setup, setSetup] = useState<boolean | null>(null);
  const [portal, setPortal] = useState<Role>("manager");
  useEffect(() => { api<{ needs_setup: boolean }>("/api/setup/status").then((r) => setSetup(r.needs_setup)).catch(() => setSetup(false)); }, []);
  if (user) return <Navigate to="/" replace />;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    if (setup) {
      if (p.length < 10) return setErr("Password must be at least 10 characters");
      if (p !== p2) return setErr("The two passwords do not match");
    }
    setBusy(true);
    try { setup ? await setupFirstAdmin(u.trim(), n.trim(), p) : await login(u.trim(), p); }
    catch (x: any) { setErr(x.message); setBusy(false); }
  };
  const sel = PORTALS.find((x) => x.role === portal)!;
  return (
    <div className="login">
      <div className="login-art">
        <div className="brand"><span className="brand-mark"><Sprout size={18} /></span><span className="brand-name">AgriNexa<small>Plantation Intelligence</small></span></div>
        <div className="login-hero">
          <span className="login-eyebrow">Oil palm · 4-module flow</span>
          <h2>Plantation intelligence for <em>oil palm estates.</em></h2>
          <ol className="login-modules">
            {MODULES.map((m) => (
              <li key={m.n}><span className="lm-num">{m.icon}</span><div><b>M{m.n} · {m.title}</b><span>{m.text}</span></div></li>
            ))}
          </ol>
        </div>
        <div>
          <div className="login-portals-head">Four portals, one sign-in</div>
          <div className="login-portals" data-testid="portal-grid">
            {PORTALS.map((x) => (
              <button type="button" key={x.role} className={`portal${portal === x.role ? " on" : ""}`} onClick={() => setPortal(x.role)}>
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
            <div className="brand login-mobile-brand"><span className="brand-mark"><Sprout size={18} /></span><span className="brand-name">AgriNexa<small>Admin · Manager · Agronomist · Worker</small></span></div>
            {setup ? <div><span className="badge brand"><ShieldCheck size={13} />First-time setup</span>
              <h1>Create administrator</h1><p className="muted small">This account manages users, estates and AI models. The screen appears only once.</p></div>
              : <div><h1>Sign in</h1><p className="muted small">Choose your portal, then use the username your admin gave you.</p></div>}
            {!setup && <>
              <div className="role-pills" role="tablist" aria-label="Portal" data-testid="role-pills">
                {PORTALS.map((x) => (
                  <button type="button" role="tab" aria-selected={portal === x.role} key={x.role} className={portal === x.role ? "on" : ""} onClick={() => setPortal(x.role)}>
                    {ROLE_LABEL[x.role]}
                  </button>
                ))}
              </div>
              <div className="role-scope" data-testid="role-scope">
                <div className="role-scope-head"><span className={`portal-ic sm r-${sel.role}`}>{sel.icon}</span><b>{ROLE_LABEL[sel.role]} portal</b>{sel.tag && <em>{sel.tag}</em>}</div>
                <ul>{sel.access.map((a) => <li key={a}>{a}</li>)}</ul>
              </div>
            </>}
            <label className="field"><span>Username</span><input className="input" name="u" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} required autoFocus
              {...(setup ? { pattern: "[A-Za-z0-9_.\\-]{3,64}", title: "3–64 letters, numbers, . _ -" } : {})} /></label>
            {setup && <label className="field"><span>Full name</span><input className="input" value={n} onChange={(e) => setN(e.target.value)} maxLength={128} /></label>}
            <label className="field"><span>Password</span><input className="input" name="p" type="password" autoComplete={setup ? "new-password" : "current-password"} value={p} onChange={(e) => setP(e.target.value)} required />
              {setup && <small>At least 10 characters</small>}</label>
            {setup && <label className="field"><span>Repeat password</span><input className="input" type="password" autoComplete="new-password" value={p2} onChange={(e) => setP2(e.target.value)} required /></label>}
            {err && <div className="notice amber" role="alert">{err}</div>}
            <button className="btn primary lg" disabled={busy}>{busy && <Loader2 size={16} className="spin" />}{setup ? "Create administrator" : `Sign in to ${ROLE_LABEL[portal]} portal`}</button>
            {!setup && <span className="muted small login-note">Your account's role decides what opens after sign-in.</span>}
          </form>
        )}
      </div>
    </div>
  );
}
