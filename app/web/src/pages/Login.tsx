import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { CheckCircle2, Loader2, ShieldCheck, Sprout } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../state";

export default function Login() {
  const { user, login, setupFirstAdmin } = useAuth();
  const [u, setU] = useState(""); const [p, setP] = useState(""); const [n, setN] = useState(""); const [p2, setP2] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const [setup, setSetup] = useState<boolean | null>(null);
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
  return (
    <div className="login">
      <div className="login-art">
        <div className="brand"><span className="brand-mark"><Sprout size={18} /></span><span className="brand-name">AgriNexa<small>Plantation Intelligence</small></span></div>
        <div>
          <h2>Plantation intelligence for <em>oil palm estates.</em></h2>
          <ul>
            <li><CheckCircle2 size={18} />1. Field Vision: cameras &amp; Meta glasses detect female / male flowers</li>
            <li><CheckCircle2 size={18} />2. Field Environment &amp; Nutrition: rain, leaf DRIS, soil, yield</li>
            <li><CheckCircle2 size={18} />3. Solutions &amp; Impact Simulator: what to do in each block</li>
            <li><CheckCircle2 size={18} />4. Inspection Assignment &amp; Final Field Record</li>
          </ul>
        </div>
        <span className="muted small">Admin · Manager · Worker</span>
      </div>
      <div className="login-form">
        {setup === null ? <Loader2 className="spin" /> : (
          <form onSubmit={submit}>
            {setup ? <div><span className="badge brand"><ShieldCheck size={13} />First-time setup</span>
              <h1 style={{ fontSize: 26, marginTop: 10 }}>Create administrator</h1></div>
              : <div><h1 style={{ fontSize: 26 }}>Sign in</h1></div>}
            <label className="field"><span>Username</span><input className="input" name="u" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} required autoFocus
              {...(setup ? { pattern: "[A-Za-z0-9_.\\-]{3,64}", title: "3–64 letters, numbers, . _ -" } : {})} /></label>
            {setup && <label className="field"><span>Full name</span><input className="input" value={n} onChange={(e) => setN(e.target.value)} maxLength={128} /></label>}
            <label className="field"><span>Password</span><input className="input" name="p" type="password" autoComplete={setup ? "new-password" : "current-password"} value={p} onChange={(e) => setP(e.target.value)} required />
              {setup && <small>At least 10 characters</small>}</label>
            {setup && <label className="field"><span>Repeat password</span><input className="input" type="password" autoComplete="new-password" value={p2} onChange={(e) => setP2(e.target.value)} required /></label>}
            {err && <div className="notice amber" role="alert">{err}</div>}
            <button className="btn primary lg" disabled={busy}>{busy && <Loader2 size={16} className="spin" />}{setup ? "Create administrator" : "Sign in"}</button>
          </form>
        )}
      </div>
    </div>
  );
}
