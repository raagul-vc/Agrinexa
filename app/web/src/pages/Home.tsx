import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Leaf, Map as MapIcon, Rocket } from "lucide-react";
import { api, type Dashboard, type User } from "../api";
import { MODULES } from "../Shell";
import { useAuth, useEstate, useLoad } from "../state";
import { fmt } from "../ui";
import { WeatherCard } from "../Weather";

export default function Home() {
  const { user, can } = useAuth();
  const { estate, estateId, estates } = useEstate();
  const { data } = useLoad(() => api<Dashboard>(`/api/feature1/dashboard${estateId ? `?estate_id=${estateId}` : ""}`), [estateId]);
  const users = useLoad(() => (can("admin") ? api<User[]>("/api/users") : Promise.resolve([])), [user?.id]);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const today = new Date().toISOString().slice(0, 10);
  const teamDone = (users.data?.length ?? 0) > 1;
  return (
    <div className="grid" style={{ gap: 22 }}>
      <section className="card hero">
        <Leaf className="leaf" size={240} />
        <h1>{greet}, {user?.full_name || user?.username}</h1>
        <p>{estate ? <><b>{estate.name}</b>{estate.region ? ` · ${estate.region}` : ""}</> : "Add an estate to get started."}</p>
        <div className="hero-stats">
          <div><b className="num">{fmt(data?.kpis.observations)}</b><span>Observations analysed</span></div>
          <div><b className="num">{fmt(data?.kpis.flowering_structures)}</b><span>Inflorescences detected</span></div>
          <div><b className="num">{fmt(data?.kpis.palms_observed)}</b><span>Palms observed</span></div>
          <div><b className="num">{fmt((data?.census.male_tags ?? 0) + (data?.census.female_tags ?? 0))}</b><span>Tagged inflorescences</span></div>
        </div>
      </section>

      {(!estates.length || !estate?.blocks.length || !data?.kpis.observations) && (
        <section className="card">
          <div className="card-head"><h3><Rocket size={16} />Get started</h3></div>
          <div className="card-body grid g-4" style={{ gap: 12 }}>
            {[
              { done: estates.length > 0, title: "Add your estate", text: "Name, region and coordinates.", to: "/settings/estates" },
              { done: !!estate?.blocks.length, title: "Add blocks", text: "Field block codes.", to: "/settings/estates" },
              { done: teamDone, title: "Add team", text: "Field staff and agronomists.", to: "/settings/users" },
              { done: !!data?.kpis.observations, title: "First capture", text: "Upload a palm photo or video.", to: "/pollination/capture" },
            ].map((s, i) => (
              <Link key={s.title} to={s.to} className="wx-stat" style={{ color: "inherit", textDecoration: "none", display: "grid", gap: 4, opacity: s.done ? 0.65 : 1 }}>
                <span style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600, color: "var(--ink)" }}>
                  {s.done ? <CheckCircle2 size={17} color="var(--good)" /> : <span className="badge brand" style={{ height: 20 }}>{i + 1}</span>}{s.title}</span>
                <span>{s.text}</span>
              </Link>))}
          </div>
        </section>
      )}

      <section className="card">
        <div className="card-head"><h3>Platform modules</h3><span className="sub">{MODULES.length} features</span></div>
        <div>
          {MODULES.map((m) => (
            <Link key={m.key} to={m.live ? "/pollination" : `/${m.key}`} className="list-row" style={{ color: "inherit", textDecoration: "none", justifyContent: "space-between", flexWrap: "wrap" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 14, minWidth: 240, flex: 1 }}>
                <div className="ic" style={{ width: 38, height: 38, borderRadius: 10, display: "grid", placeItems: "center", flex: "none",
                  background: m.live ? "var(--brand)" : "var(--surface-3)", color: m.live ? "#fff" : "var(--ink-2)" }}>
                  <m.icon size={18} />
                </div>
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <b>Module {m.n}: {m.name}</b>
                    <span className={`badge ${m.live ? "good" : "outline"}`}>{m.live ? <><span className="dot" />Live</> : "Planned"}</span>
                  </div>
                  <div className="small muted">{m.desc}</div>
                </div>
              </div>
              <span className={m.live ? "btn primary sm" : "btn ghost sm"}>
                {m.live ? "Open" : "View"} <ArrowRight size={14} />
              </span>
            </Link>
          ))}
        </div>
      </section>

      <div className="grid g-main">
        <WeatherCard estateId={estateId} end={today} title={estate ? `Estate weather · ${estate.name} (7 days)` : "Estate weather (7 days)"} />
        <section className="card card-pad" style={{ display: "grid", gap: 12, alignContent: "start" }}>
          <h3 style={{ fontSize: 15 }}>Today's summary</h3>
          <div className="list-row" style={{ padding: "10px 0" }}><span className="badge brand">{fmt(data?.kpis.pending_reviews)}</span><span>Detections awaiting review</span></div>
          <div className="list-row" style={{ padding: "10px 0" }}><span className="badge info">{fmt(data?.kpis.in_progress)}</span><span>Uploads processing</span></div>
          <div className="list-row" style={{ padding: "10px 0" }}><span className={`badge ${data?.kpis.failed ? "bad" : ""}`}>{fmt(data?.kpis.failed)}</span><span>Failed analyses</span></div>
          <div className="actions">
            <Link to="/pollination" className="btn primary">Open dashboard <ArrowRight size={15} /></Link>
            <Link to="/map" className="btn"><MapIcon size={15} />Block map</Link>
          </div>
        </section>
      </div>
    </div>
  );
}
