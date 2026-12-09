import { Link } from "react-router-dom";
import { ArrowDown, ArrowRight, Brain, CheckCircle2, FileText, FlaskConical, Flower2, Leaf, Map as MapIcon, Network, Rocket, ScanSearch } from "lucide-react";
import { api, type Dashboard, type User } from "../api";
import { PLANNED_MODULES } from "../Shell";
import { ENABLE_MODULE_5 } from "../features";
import { useAuth, useEstate, useLoad } from "../state";
import { DataBadge, fmt } from "../ui";
import { WeatherCard } from "../Weather";

interface F2Summary {
  yield_mode: "monthly" | "annual" | null; monthly_yield_rows: number; annual_cohort_rows: number; blocks_with_yield: number;
  year_from: number | null; year_to: number | null; leaf_samples: number; soil_samples: number; treatments: number; weather_months: number;
}

interface M4Summary { tasks: Record<string, number>; overdue: number; reports: Record<string, number>; hit_rate: { judged: number; confirmed: number } }

interface M5Overview { real: { id: number; m5: { edge_nodes: number } }[]; non_real: { m5: { edge_nodes: number } }[]; pooling: { compatible: number[] } }

export default function Home() {
  const { user, can } = useAuth();
  const { estate, estateId, estates } = useEstate();
  const { data } = useLoad(() => api<Dashboard>(`/api/feature1/dashboard${estateId ? `?estate_id=${estateId}` : ""}`), [estateId]);
  const m2 = useLoad(() => (estateId ? api<F2Summary>(`/api/feature2/summary?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const m3 = useLoad(() => (estateId ? api<unknown[]>(`/api/feature3/scenarios?estate_id=${estateId}`) : Promise.resolve([])), [estateId]);
  const m4 = useLoad(() => (estateId ? api<M4Summary>(`/api/feature4/summary?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const m5 = useLoad(() => (ENABLE_MODULE_5 ? api<M5Overview>("/api/feature5/overview") : Promise.resolve(null)), [estateId]);
  const users = useLoad(() => (can("admin") ? api<User[]>("/api/users") : Promise.resolve([])), [user?.id]);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const today = new Date().toISOString().slice(0, 10);
  const teamDone = (users.data?.length ?? 0) > 1;

  const s = m2.data;
  const tags = (data?.census.male_tags ?? 0) + (data?.census.female_tags ?? 0);
  const yieldRows = s ? s.monthly_yield_rows + s.annual_cohort_rows : null;
  const labs = s ? s.leaf_samples + s.soil_samples : null;
  const years = s?.year_from != null ? (s.year_from === s.year_to ? `${s.year_from}` : `${s.year_from}–${s.year_to}`) : null;
  const hasAnyData = !!data?.kpis.observations || !!yieldRows || !!s?.treatments || !!labs;

  const flow = [
    {
      key: "pollination", n: 1, name: "Field Vision (Cameras & Meta Glasses)", icon: Flower2, to: "/pollination",
      does: "Field cameras, Meta smart-glasses and phone uploads are analysed automatically: flowers are detected and each one is classified female / male / dead male, plus census fruit set.",
      facts: [`${fmt(data?.kpis.observations)} captures analysed`, `${fmt(tags)} tagged inflorescences`],
      feeds: "Flower counts, the male / female ratio and capture gaps become block deficits for Module 3.",
    },
    {
      key: "learning", n: 2, name: "Field Environment & Nutrition", icon: Brain, to: "/learning",
      does: s?.yield_mode === "annual"
        ? "Benchmarks cohorts against age peers and forecasts next-year yield with the evaluated annual Ridge model."
        : "Benchmarks blocks against age peers, forecasts next-month yield with the evaluated Ridge model, and scores leaf nutrients with DRIS.",
      facts: s ? [
        s.yield_mode ? `${fmt(yieldRows)} ${s.yield_mode === "annual" ? "cohort-years" : "block-months"}${years ? ` (${years})` : ""}` : "No yield history yet",
        `${fmt(labs)} leaf / soil labs`, `${fmt(s.treatments)} treatments`,
      ] : [],
      feeds: "Rainfall, leaf DRIS deficiencies and yield gaps become block deficits for Module 3; its Ridge models drive the impact simulator.",
    },
    {
      key: "simulator", n: 3, name: "Solutions & Impact Simulator", icon: FlaskConical, to: "/simulator",
      does: "Turns Module 1 + 2 deficits into concrete block solutions (assisted pollination, fertiliser, moisture conservation, capture) and tests their yield impact with what-if scenarios.",
      facts: [s?.yield_mode ? `${s.yield_mode === "annual" ? "Annual" : "Monthly"} model · ${fmt(s.blocks_with_yield)} blocks` : "Needs Module 2 yield data", `${fmt(m3.data?.length)} saved scenarios`],
      feeds: "A manager assigns any solution to a worker as a Module 4 task in one click.",
    },
    {
      key: "inspection", n: 4, name: "Inspection Assignment & Field Record", icon: ScanSearch, to: "/inspection",
      does: "Managers assign block inspections with the solution to apply; workers record what they did and the result with photo evidence; a second person verifies it.",
      facts: m4.data ? [
        `${fmt(m4.data.reports.open)} open field reports`,
        `${fmt(m4.data.tasks.open + m4.data.tasks.in_progress + m4.data.tasks.completed)} active inspections${m4.data.overdue ? ` (${m4.data.overdue} overdue)` : ""}`,
        `${fmt(m4.data.tasks.verified)} verified`,
      ] : [],
      feeds: "Verified field actions are logged back to Module 2 as treatments and feedback.",
    },
    ...(!ENABLE_MODULE_5 ? [] : [{
      key: "network", n: 5, name: "Plantation Network", icon: Network, to: "/network",
      does: "Compares real estates without mixing units or demo data, learns one monthly Ridge across estates from aggregates only (FedRidge), and packages models for field devices.",
      facts: m5.data ? [
        `${fmt(m5.data.real.length)} real estates`,
        `${fmt(m5.data.pooling.compatible.length)} pool-ready (monthly schema)`,
        `${fmt([...m5.data.real, ...m5.data.non_real].reduce((a, e) => a + e.m5.edge_nodes, 0))} edge nodes`,
      ] : [],
      feeds: null,
    }]),
  ];

  return (
    <div className="grid" style={{ gap: 22 }}>
      <section className="card hero">
        <Leaf className="leaf" size={240} />
        <h1>{greet}, {user?.full_name || user?.username}</h1>
        <p>{estate ? <><b>{estate.name}</b>{estate.region ? ` · ${estate.region}` : ""} <DataBadge c={estate.data_class} /></> : "Add an estate to get started."}</p>
        <div className="hero-stats">
          <div><b className="num">{fmt(data?.kpis.observations)}</b><span>Captures analysed</span></div>
          <div><b className="num">{fmt(tags)}</b><span>Tagged inflorescences</span></div>
          <div><b className="num">{fmt(yieldRows)}</b><span>{s?.yield_mode === "annual" ? "Yield cohort-years" : "Yield block-months"}</span></div>
          <div><b className="num">{fmt(labs)}</b><span>Leaf &amp; soil labs</span></div>
        </div>
        {estate && <div style={{ marginTop: 14, position: "relative" }}>
          <Link to="/report" className="btn primary sm"><FileText size={14} />Executive estate dossier</Link></div>}
      </section>

      {(!estates.length || (estate && !estate.blocks.length) || (s && data && !hasAnyData)) && (
        <section className="card">
          <div className="card-head"><h3><Rocket size={16} />Get started</h3></div>
          <div className="card-body grid g-4" style={{ gap: 12 }}>
            {[
              { done: estates.length > 0, title: "Add your estate", text: "Name, region and coordinates.", to: "/settings/estates" },
              { done: !!estate?.blocks.length, title: "Add blocks", text: "Field block codes.", to: "/settings/estates" },
              { done: teamDone, title: "Add team", text: "Managers, agronomists and workers.", to: "/settings/users" },
              { done: hasAnyData, title: "Add data", text: "A palm capture, or yield records in Self-Learning.", to: "/pollination/capture" },
            ].map((st, i) => (
              <Link key={st.title} to={st.to} className="wx-stat" style={{ color: "inherit", textDecoration: "none", display: "grid", gap: 4, opacity: st.done ? 0.65 : 1 }}>
                <span style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600, color: "var(--ink)" }}>
                  {st.done ? <CheckCircle2 size={17} color="var(--good)" /> : <span className="badge brand" style={{ height: 20 }}>{i + 1}</span>}{st.title}</span>
                <span>{st.text}</span>
              </Link>))}
          </div>
        </section>
      )}

      <section className="card">
        <div className="card-head"><h3>How the modules connect</h3><span className="sub">{estate ? `counts for ${estate.name}` : ""}</span></div>
        <div>
          {flow.map((m) => (
            <div key={m.key}>
              <Link to={m.to} className="list-row" style={{ color: "inherit", textDecoration: "none", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
                <div style={{ display: "flex", alignItems: "flex-start", gap: 14, minWidth: 0, flex: "1 1 280px" }}>
                  <div style={{ width: 38, height: 38, borderRadius: 10, display: "grid", placeItems: "center", flex: "none", background: "var(--brand)", color: "#fff" }}>
                    <m.icon size={18} />
                  </div>
                  <div style={{ minWidth: 0 }}>
                    <b>{m.n}. {m.name}</b>
                    <div className="small muted">{m.does}</div>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                      {m.facts.map((f) => <span key={f} className="badge outline">{f}</span>)}
                    </div>
                  </div>
                </div>
                <span className="btn primary sm">Open <ArrowRight size={14} /></span>
              </Link>
              {m.feeds && (
                <div className="small muted" style={{ display: "flex", alignItems: "center", gap: 6, padding: "0 16px 10px 68px" }}>
                  <ArrowDown size={13} />{m.feeds}
                </div>
              )}
            </div>
          ))}
          {PLANNED_MODULES.length > 0 && <Link to="/modules" className="list-row small muted" style={{ color: "inherit", textDecoration: "none" }}>
            <span>Coming next: {PLANNED_MODULES.map((m) => m.name).join(" · ")}</span>
            <ArrowRight size={14} style={{ marginLeft: "auto" }} />
          </Link>}
        </div>
      </section>

      <div className="grid g-main">
        <WeatherCard estateId={estateId} end={today} title={estate ? `Estate weather · ${estate.name} (7 days)` : "Estate weather (7 days)"} />
        <section className="card card-pad" style={{ display: "grid", gap: 12, alignContent: "start" }}>
          <h3 style={{ fontSize: 15 }}>Pollination review queue</h3>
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
