import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  BadgeCheck, Brain, Building2, Camera, ChevronDown, ChevronRight, ClipboardList, Cpu, FlaskConical, Flower2,
  Gauge, FileText, Home, Images, LayoutDashboard, LayoutGrid, LogOut, Map as MapIcon, MapPin, Network, ScanSearch, Sprout, Users,
} from "lucide-react";
import { useAuth, useEstate, useLoad } from "./state";
import { api } from "./api";
import { initials } from "./ui";

export const MODULES = [
  { n: 1, key: "pollination", name: "Pollination Intelligence", icon: Flower2, live: true,
    desc: "Inflorescence detection, video counting, field census, and weather." },
  { n: 2, key: "learning", name: "Self-Learning Intelligence", icon: Brain, live: false,
    desc: "Block yield, nutrient, and treatment analytics." },
  { n: 3, key: "simulator", name: "Scenario Simulator", icon: FlaskConical, live: false,
    desc: "What-if simulation for rainfall, fertiliser, and harvesting." },
  { n: 4, key: "inspection", name: "Inspection Agent", icon: ScanSearch, live: false,
    desc: "Prioritised field inspections from worker photos and notes." },
  { n: 5, key: "network", name: "Plantation Network", icon: Network, live: false,
    desc: "Edge inference and cross-estate learning." },
] as const;

function useOutside(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && close();
    const k = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("mousedown", h); document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [open, close]);
  return ref;
}

function Menu({ label, icon, children }: { label: ReactNode; icon?: ReactNode; children: (close: () => void) => ReactNode }) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const ref = useOutside(open, close);
  return (
    <div className="menu" ref={ref}>
      <button className="menu-btn" aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)}>{icon}{label}<ChevronDown size={14} /></button>
      {open && <div className="dropdown" role="menu">{children(close)}</div>}
    </div>
  );
}

function Tab({ to, icon, children, end, right }: { to: string; icon: ReactNode; children: ReactNode; end?: boolean; right?: ReactNode }) {
  return <NavLink to={to} end={end} className={({ isActive }) => `tab${isActive ? " active" : ""}`}>{icon}{children}{right}</NavLink>;
}

export default function Shell() {
  const { user, logout, can } = useAuth();
  const { estates, estateId, setEstateId } = useEstate();
  const loc = useLocation(); const nav = useNavigate();
  const pending = useLoad(() => (can("agronomist", "admin") ? api<{ remaining: number }>("/api/feature1/review-queue?limit=1") : Promise.resolve({ remaining: 0 })), [loc.pathname]);
  const settings = loc.pathname.startsWith("/settings") || loc.pathname.startsWith("/modules") || MODULES.some((m) => !m.live && loc.pathname.startsWith(`/${m.key}`));
  const inPollination = loc.pathname.startsWith("/pollination") || loc.pathname.startsWith("/map");
  const [pollOpen, setPollOpen] = useState(inPollination);
  useEffect(() => { setPollOpen(inPollination); }, [inPollination]);
  return (
    <div className="app">
      <header className="topnav">
        <div className="topnav-row r1">
          <Link to="/" className="brand" aria-label="AgriNexa home"><span className="brand-mark"><Sprout size={18} /></span>
            <span className="brand-name">AgriNexa<small>Plantation Intelligence</small></span></Link>
          {estates.length > 0 && (
            <label className="estate-pill" title="Estate">
              <MapPin size={15} />
              <select value={estateId ?? ""} onChange={(e) => setEstateId(Number(e.target.value))} aria-label="Select estate">
                {estates.map((e) => <option key={e.id} value={e.id}>{e.name}{e.data_class !== "real" ? ` (${e.data_class})` : ""}</option>)}
              </select>
            </label>
          )}
          <div className="spacer" />
          <Menu label={<span className="txt">Modules</span>} icon={<LayoutGrid size={16} />}>
            {(close) => <>
              {MODULES.map((m) => (
                <Link key={m.key} to={m.live ? "/pollination" : `/${m.key}`} className={`dd-item${m.live ? " live" : ""}`} onClick={close}>
                  <span className="ic"><m.icon size={17} /></span>
                  <span><b>{m.name} {m.live ? <span className="badge good" style={{ marginLeft: 4 }}>Live</span> : <span className="badge outline" style={{ marginLeft: 4 }}>Soon</span>}</b><span>Module {m.n}</span></span>
                </Link>))}
              <div className="dd-sep" />
              <Link to="/modules" className="dd-item" onClick={close}><span className="ic"><LayoutGrid size={17} /></span><span><b>All modules</b></span></Link>
            </>}
          </Menu>
          <Menu label={<span className="avatar" aria-hidden="true">{initials(user?.full_name || user?.username || "")}</span>}>
            {(close) => <>
              <div style={{ padding: "8px 10px 10px" }}><b>{user?.full_name || user?.username}</b><div className="muted small" style={{ textTransform: "capitalize" }}>{user?.role}</div></div>
              <div className="dd-sep" />
              <Link to="/settings/estates" className="dd-item" onClick={close}><span className="ic"><Building2 size={16} /></span><span><b>Estates & blocks</b></span></Link>
              {can("admin") && <Link to="/settings/users" className="dd-item" onClick={close}><span className="ic"><Users size={16} /></span><span><b>Users</b></span></Link>}
              <Link to="/settings/models" className="dd-item" onClick={close}><span className="ic"><Cpu size={16} /></span><span><b>AI models</b></span></Link>
              <div className="dd-sep" />
              <button className="dd-item" onClick={() => { close(); logout(); nav("/login"); }}><span className="ic"><LogOut size={16} /></span><span><b>Sign out</b></span></button>
            </>}
          </Menu>
        </div>
        {!settings && (
          <nav className="topnav-row r2" aria-label="Primary navigation">
            <Tab to="/" end icon={<Home size={15} />}>Overview</Tab>
            <button type="button" className={`tab${inPollination || pollOpen ? " active" : ""}`} style={{ border: 0, background: inPollination || pollOpen ? undefined : "transparent", cursor: "pointer" }}
              aria-expanded={pollOpen} onClick={() => setPollOpen((v) => !v)}>
              <Flower2 size={15} />Pollination{pollOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
            {pollOpen && <>
              <span className="tab-module" style={{ marginLeft: 4, paddingRight: 4, borderRightWidth: 1, height: 18 }} />
              <Tab to="/pollination" end icon={<LayoutDashboard size={15} />}>Dashboard</Tab>
              <Tab to="/map" icon={<MapIcon size={15} />}>Block map</Tab>
              <Tab to="/pollination/observations" icon={<Images size={15} />}>Captures</Tab>
              <Tab to="/pollination/census" icon={<ClipboardList size={15} />}>Field census</Tab>
              <Tab to="/pollination/conditions" icon={<Gauge size={15} />}>Conditions</Tab>
              {can("agronomist", "admin") && <Tab to="/pollination/review" icon={<BadgeCheck size={15} />}
                right={pending.data && pending.data.remaining > 0 ? <span className="count">{pending.data.remaining}</span> : undefined}>Expert review</Tab>}
              <Tab to="/pollination/report" icon={<FileText size={15} />}>Reports</Tab>
            </>}
            <div className="spacer" />
            {can("field", "admin") && (pollOpen || inPollination) && <Link to="/pollination/capture" className="btn primary sm"><Camera size={15} />New capture</Link>}
          </nav>
        )}
      </header>
      <main className="content"><Outlet /></main>
    </div>
  );
}
