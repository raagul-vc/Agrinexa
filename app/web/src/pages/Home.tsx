import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, ChevronDown, ChevronRight, Leaf, Map as MapIcon, Rocket } from "lucide-react";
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
  const [showPlanned, setShowPlanned] = useState(false);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const today = new Date().toISOString().slice(0, 10);
  const teamDone = (users.data?.length ?? 0) > 1;
  const liveMod = MODULES[0];
  const plannedMods = MODULES.slice(1);
  return (
    <div className="grid" style={{ gap: 22 }}>
      <section className="card hero">
        <Leaf className="leaf" size={240} />
        <h1>{greet}, {user?.full_name || user?.username}</h1>
        <p>{estate ? <><b>{estate.name}</b>{estate.region ? ` · ${estate.region}` : ""}</> : "Add an estate to get started."}</p>
        <div className="hero-stats">
          <div><b className="num">{fmt(data?.kpis.observations)}</b><span>observations analysed</span></div>
          <div><b className="num">{fmt(data?.kpis.flowering_structures)}</b><span>inflorescences detected</span></div>
          <div><b className="num">{fmt(data?.kpis.palms_observed)}</b><span>palms observed</span></div>
          <div><b className="num">{fmt((data?.census.male_tags ?? 0) + (data?.census.female_tags ?? 0))}</b><span>tagged inflorescences</span></div>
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

      <div className="grid" style={{ gap: 14 }}>
        <Link to="/pollination" className="card module live" style={{ display: "flex", flexDirection: "row", alignItems: "center", gap: 18, flexWrap: "wrap" }}>
          <div className="mi"><liveMod.icon size={22} /></div>
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className="muted small strong">Module {liveMod.n}</span>
              <span className="badge good"><span className="dot" />Live</span>
            </div>
            <h3 style={{ marginTop: 2 }}>{liveMod.name}</h3>
            <p style={{ margin: "4px 0 0" }}>{liveMod.desc}</p>
          </div>
          <span className="btn primary">Open <ArrowRight size={15} /></span>
        </Link>

        <section className="card">
          <button type="button" className="card-head" style={{ width: "100%", border: 0, background: "transparent", cursor: "pointer", borderBottom: showPlanned ? "1px solid var(--line)" : 0 }}
            aria-expanded={showPlanned} onClick={() => setShowPlanned((v) => !v)}>
            <h3>{showPlanned ? <ChevronDown size={16} /> : <ChevronRight size={16} />}Upcoming modules <span className="badge outline">{plannedMods.length}</span></h3>
            <span className="sub">{showPlanned ? "Hide" : "Show"}</span>
          </button>
          {showPlanned && (
            <div className="card-body grid g-2">
              {plannedMods.map((m) => (
                <Link key={m.key} to={`/${m.key}`} className="card module" style={{ boxShadow: "none" }}>
                  <span className="badge num-badge outline">Planned</span>
                  <div className="mi"><m.icon size={20} /></div>
                  <div><div className="muted small strong">Module {m.n}</div><h3>{m.name}</h3></div>
                  <p>{m.desc}</p>
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid g-main">
        <WeatherCard estateId={estateId} end={today} />
        <section className="card card-pad" style={{ display: "grid", gap: 12, alignContent: "start" }}>
          <h3 style={{ fontSize: 15 }}>Today's work</h3>
          <div className="list-row" style={{ padding: "10px 0" }}><span className="badge brand">{fmt(data?.kpis.pending_reviews)}</span>detections awaiting review</div>
          <div className="list-row" style={{ padding: "10px 0" }}><span className="badge info">{fmt(data?.kpis.in_progress)}</span>uploads processing</div>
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
