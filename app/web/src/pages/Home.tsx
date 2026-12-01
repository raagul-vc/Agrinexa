import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Leaf, Map as MapIcon, Rocket } from "lucide-react";
import { api, type Dashboard } from "../api";
import { MODULES } from "../Shell";
import { useAuth, useEstate, useLoad } from "../state";
import { fmt } from "../ui";
import { WeatherCard } from "../Weather";

export default function Home() {
  const { user } = useAuth();
  const { estate, estateId, estates } = useEstate();
  const { data } = useLoad(() => api<Dashboard>(`/api/feature1/dashboard${estateId ? `?estate_id=${estateId}` : ""}`), [estateId]);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const today = new Date().toISOString().slice(0, 10);
  return (
    <div className="grid" style={{ gap: 22 }}>
      <section className="card hero">
        <Leaf className="leaf" size={240} />
        <h1>{greet}, {user?.full_name || user?.username}</h1>
        <p>{estate ? <>You are viewing <b>{estate.name}</b>{estate.region ? ` · ${estate.region}` : ""}.</> : "Add an estate to get started."} Here is what is happening across your plantation.</p>
        <div className="hero-stats">
          <div><b className="num">{fmt(data?.kpis.observations)}</b><span>observations analysed</span></div>
          <div><b className="num">{fmt(data?.kpis.flowering_structures)}</b><span>inflorescences detected</span></div>
          <div><b className="num">{fmt(data?.kpis.palms_observed)}</b><span>palms observed</span></div>
          <div><b className="num">{fmt((data?.census.male_tags ?? 0) + (data?.census.female_tags ?? 0))}</b><span>tagged inflorescences</span></div>
        </div>
      </section>

      {(!estates.length || !estate?.blocks.length || !data?.kpis.observations) && (
        <section className="card">
          <div className="card-head"><h3><Rocket size={16} />Get started</h3><span className="sub">a few steps before the first capture</span></div>
          <div className="card-body grid g-4" style={{ gap: 12 }}>
            {[
              { done: estates.length > 0, title: "Add your estate", text: "Name, region and location (for weather).", to: "/settings/estates", who: "admin" },
              { done: !!estate?.blocks.length, title: "Add its blocks", text: "Block codes as used in the field.", to: "/settings/estates", who: "admin" },
              { done: false, title: "Add your team", text: "Field staff and agronomists.", to: "/settings/users", who: "admin" },
              { done: !!data?.kpis.observations, title: "First capture", text: "Upload a photo or video of a palm.", to: "/pollination/capture", who: "field" },
            ].map((s, i) => (
              <Link key={s.title} to={s.to} className="wx-stat" style={{ color: "inherit", textDecoration: "none", display: "grid", gap: 4, opacity: s.done ? 0.65 : 1 }}>
                <span style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600, color: "var(--ink)" }}>
                  {s.done ? <CheckCircle2 size={17} color="var(--good)" /> : <span className="badge brand" style={{ height: 20 }}>{i + 1}</span>}{s.title}</span>
                <span>{s.text}</span>
              </Link>))}
          </div>
        </section>
      )}

      <div>
        <div className="page-head" style={{ marginBottom: 14 }}><div><h1 style={{ fontSize: 18 }}>AI modules</h1><p>One platform, five connected modules. Each is released after its data has been validated.</p></div></div>
        <div className="grid g-3">
          {MODULES.map((m) => (
            <Link key={m.key} to={m.live ? "/pollination" : `/${m.key}`} className={`card module${m.live ? " live" : ""}`}>
              <span className={`badge num-badge ${m.live ? "good" : "outline"}`}>{m.live ? <><span className="dot" />Live · prototype</> : "Planned"}</span>
              <div className="mi"><m.icon size={22} /></div>
              <div><div className="muted small strong">Module {m.n}</div><h3>{m.name}</h3></div>
              <p>{m.desc}</p>
              {m.live && <span className="strong" style={{ color: "var(--brand)", display: "flex", alignItems: "center", gap: 6, fontSize: 13.5 }}>Open module <ArrowRight size={15} /></span>}
            </Link>
          ))}
        </div>
      </div>

      <div className="grid g-main">
        <WeatherCard estateId={estateId} end={today} />
        <section className="card card-pad" style={{ display: "grid", gap: 12, alignContent: "start" }}>
          <h3 style={{ fontSize: 15 }}>Today's work</h3>
          <div className="list-row" style={{ padding: "10px 0" }}><span className="badge brand">{fmt(data?.kpis.pending_reviews)}</span>detections waiting for expert review</div>
          <div className="list-row" style={{ padding: "10px 0" }}><span className="badge info">{fmt(data?.kpis.in_progress)}</span>uploads being analysed</div>
          <div className="list-row" style={{ padding: "10px 0" }}><span className={`badge ${data?.kpis.failed ? "bad" : ""}`}>{fmt(data?.kpis.failed)}</span>failed analyses</div>
          <div className="actions">
            <Link to="/pollination" className="btn primary">Open dashboard <ArrowRight size={15} /></Link>
            <Link to="/map" className="btn"><MapIcon size={15} />Block map</Link>
          </div>
        </section>
      </div>
    </div>
  );
}
