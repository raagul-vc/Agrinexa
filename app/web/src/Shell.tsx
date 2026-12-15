import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Brain, Building2, Camera, ChevronDown, ClipboardCheck, ClipboardList, FileText, FlaskConical, Flower2,
  Home, Inbox, Images, LayoutDashboard, LayoutGrid, LogOut, Map as MapIcon, MapPin, Network, ScanSearch, Sprout, Target, TrendingUp, Users,
} from "lucide-react";
import { roleLabel } from "./api";
import { ENABLE_MODULE_5 } from "./features";
import { useAuth, useEstate } from "./state";
import { estateLabel, initials } from "./ui";

const ALL_MODULES = [
  { n: 1, key: "pollination", name: "Field Vision", icon: Flower2, live: true,
    desc: "Field cameras, Meta glasses and uploads: flower detection with automatic female / male classification, census and weather." },
  { n: 2, key: "learning", name: "Field Conditions & Nutrition", icon: Brain, live: true,
    desc: "Rainfall, soil health, leaf nutrients and monthly harvest by block." },
  { n: 3, key: "simulator", name: "Block Solutions", icon: FlaskConical, live: true,
    desc: "Every block rated by risk, with one bundled solution per worker team." },
  { n: 4, key: "inspection", name: "Inspection & Field Record", icon: ScanSearch, live: true,
    desc: "Assign inspections with the solution to apply; workers record the result; a second person verifies." },
  { n: 6, key: "yield", name: "Yield Prediction", icon: TrendingUp, live: true,
    desc: "AI yield forecast per block, the yield lost to pollination and nutrition issues, and the gain after Block Solutions." },
  { n: 5, key: "network", name: "Plantation Network", icon: Network, live: true,
    desc: "Cross-estate comparison, federated Ridge learning without sharing raw rows, and edge model packaging." },
] as const;

/** Module 5 stays in the code but is hidden unless ENABLE_MODULE_5 is set (see features.ts). */
export const MODULES = ALL_MODULES.filter((m) => m.n !== 5 || ENABLE_MODULE_5);
export const LIVE_MODULES = MODULES.filter((m) => m.live);
export const PLANNED_MODULES = MODULES.filter((m) => !m.live);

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
  const settings = loc.pathname.startsWith("/settings") || loc.pathname.startsWith("/modules") || MODULES.some((m) => !m.live && loc.pathname.startsWith(`/${m.key}`));
  const inPollination = loc.pathname.startsWith("/pollination") || loc.pathname.startsWith("/map");
  const inLearning = loc.pathname.startsWith("/learning");
  const inSimulator = loc.pathname.startsWith("/simulator");
  const inInspection = loc.pathname.startsWith("/inspection");
  const inNetwork = loc.pathname.startsWith("/network");
  const inYield = loc.pathname.startsWith("/yield");
  const inReport = loc.pathname === "/report";
  const globalPage = settings || inNetwork;
  const worker = user?.role === "worker";
  return (
    <div className="app">
      <header className="topnav">
        <div className="topnav-row r1">
          <Link to="/" className="brand" aria-label="AgriNexa home"><span className="brand-mark"><Sprout size={18} /></span>
            <span className="brand-name">AgriNexa<small>Plantation Intelligence</small></span></Link>
          {/* The estate selector only filters single-estate pages; global pages never show it, so nobody
              thinks the Network view or Settings are filtered to one estate. */}
          {estates.length > 0 && !globalPage && (
            <label className="estate-pill" title="Estate shown on this page">
              <MapPin size={15} />
              <select value={estateId ?? ""} onChange={(e) => setEstateId(Number(e.target.value))} aria-label="Select estate">
                {estates.map((e) => <option key={e.id} value={e.id}>{estateLabel(e)}</option>)}
              </select>
            </label>
          )}
          {inNetwork && <span className="estate-pill static" aria-label="Network view covers all estates"><Network size={15} />All estates<span className="pill-extra"> · Network view</span></span>}
          <div className="spacer" />
          {!worker && <Menu label={<span className="txt">Modules</span>} icon={<LayoutGrid size={16} />}>
            {(close) => <>
              {LIVE_MODULES.map((m) => (
                <Link key={m.key} to={`/${m.key}`} className="dd-item live" onClick={close}>
                  <span className="ic"><m.icon size={17} /></span>
                  <span><b>{m.name}</b><span>{m.desc}</span></span>
                </Link>))}
              <div className="dd-sep" />
              {!can("admin") && <Link to="/overview" className="dd-item" onClick={close}><span className="ic"><Home size={17} /></span><span><b>Estate overview</b><span>All four modules at a glance</span></span></Link>}
              <Link to="/modules" className="dd-item" onClick={close}><span className="ic"><LayoutGrid size={17} /></span><span><b>All modules</b><span>{PLANNED_MODULES.length ? `${PLANNED_MODULES.length} modules planned` : `${LIVE_MODULES.length} modules live`}</span></span></Link>
            </>}
          </Menu>}
          <Menu label={<span className="avatar" aria-hidden="true">{initials(user?.full_name || user?.username || "")}</span>}>
            {(close) => <>
              <div style={{ padding: "8px 10px 10px" }}><b>{user?.full_name || user?.username}</b><div className="muted small" data-testid="role-label">{roleLabel(user?.role)}</div></div>
              <div className="dd-sep" />
              {!worker && <Link to="/settings/estates" className="dd-item" onClick={close}><span className="ic"><Building2 size={16} /></span><span><b>Estates & blocks</b></span></Link>}
              {can("admin") && <Link to="/settings/users" className="dd-item" onClick={close}><span className="ic"><Users size={16} /></span><span><b>Users</b></span></Link>}
              <div className="dd-sep" />
              <button className="dd-item" onClick={() => { close(); logout(); nav("/login"); }}><span className="ic"><LogOut size={16} /></span><span><b>Sign out</b></span></button>
            </>}
          </Menu>
        </div>
        {!settings && worker && (
          <nav className="topnav-row r2" aria-label="Worker navigation" data-testid="worker-nav">
            <Tab to="/tasks" icon={<ClipboardCheck size={15} />}>My tasks</Tab>
            <Tab to="/pollination/observations" icon={<Images size={15} />}>My captures</Tab>
            <Tab to="/pollination/census" icon={<ClipboardList size={15} />}>Field census</Tab>
            <div className="spacer" />
            <Link to="/pollination/capture" className="btn primary sm"><Camera size={15} />New capture</Link>
          </nav>
        )}
        {!settings && !worker && (
          <nav className="topnav-row r2" aria-label="Primary navigation">
            {user?.role === "agronomist" ? <Tab to="/expert" icon={<Inbox size={15} />}>Expert inbox</Tab>
              : user?.role === "manager" ? <Tab to="/priorities" icon={<Target size={15} />}>Priorities</Tab>
              : <Tab to="/" end icon={<Home size={15} />}>Overview</Tab>}
            {inPollination && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><Flower2 size={15} />Field Vision</span>
              <Tab to="/pollination" end icon={<LayoutDashboard size={15} />}>Dashboard</Tab>
              <Tab to="/map" icon={<MapIcon size={15} />}>Block map</Tab>
              <Tab to="/pollination/observations" icon={<Images size={15} />}>Captures</Tab>
              <Tab to="/pollination/census" icon={<ClipboardList size={15} />}>Field census</Tab>
            </>}
            {inLearning && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><Brain size={15} />Field Conditions</span>
              <Tab to="/learning" end icon={<LayoutDashboard size={15} />}>Field overview</Tab>
            </>}
            {inSimulator && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><FlaskConical size={15} />Solutions</span>
              <Tab to="/simulator" end icon={<LayoutDashboard size={15} />}>Block solutions</Tab>
            </>}
            {inInspection && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><ScanSearch size={15} />Inspection</span>
              <Tab to="/inspection" end icon={<LayoutDashboard size={15} />}>Assign &amp; verify</Tab>
            </>}
            {inYield && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><TrendingUp size={15} />Yield</span>
              <Tab to="/yield" end icon={<LayoutDashboard size={15} />}>Yield prediction</Tab>
            </>}
            {inNetwork && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><Network size={15} />Network</span>
              <Tab to="/network" end icon={<LayoutDashboard size={15} />}>Network &amp; Edge</Tab>
            </>}
            {inReport && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><FileText size={15} />Report</span>
              <Tab to="/report" end icon={<LayoutDashboard size={15} />}>Executive dossier</Tab>
            </>}
            <div className="spacer" />
            {can("worker", "admin") && inPollination && <Link to="/pollination/capture" className="btn primary sm"><Camera size={15} />New capture</Link>}
          </nav>
        )}
      </header>
      <main className="content"><Outlet /></main>
    </div>
  );
}
