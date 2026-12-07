import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Brain, Building2, Camera, ChevronDown, ClipboardList, Cpu, FileText, FlaskConical, Flower2,
  Home, Images, LayoutDashboard, LayoutGrid, LogOut, Map as MapIcon, MapPin, Network, ScanSearch, Sprout, Users,
} from "lucide-react";
import { useAuth, useEstate } from "./state";
import { initials } from "./ui";

export const MODULES = [
  { n: 1, key: "pollination", name: "Pollination Intelligence", icon: Flower2, live: true,
    desc: "Inflorescence detection, video counting, field census, and weather." },
  { n: 2, key: "learning", name: "Self-Learning Intelligence", icon: Brain, live: true,
    desc: "Block yield, nutrient, and treatment analytics." },
  { n: 3, key: "simulator", name: "Scenario Simulator", icon: FlaskConical, live: true,
    desc: "What-if yield scenarios for rainfall, fertiliser, and harvesting." },
  { n: 4, key: "inspection", name: "Inspection Agent", icon: ScanSearch, live: true,
    desc: "Evidence-ranked block inspections from field reports and Modules 1–2, with verified findings." },
  { n: 5, key: "network", name: "Plantation Network", icon: Network, live: true,
    desc: "Cross-estate comparison, federated Ridge learning without sharing raw rows, and edge model packaging." },
] as const;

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
  const inReport = loc.pathname === "/report";
  const globalPage = settings || inNetwork;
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
                {estates.map((e) => <option key={e.id} value={e.id}>{e.name}{e.data_class !== "real" ? ` (${e.data_class})` : ""}</option>)}
              </select>
            </label>
          )}
          {inNetwork && <span className="estate-pill static" aria-label="Network view covers all estates"><Network size={15} />All estates<span className="pill-extra"> · Network view</span></span>}
          <div className="spacer" />
          <Menu label={<span className="txt">Modules</span>} icon={<LayoutGrid size={16} />}>
            {(close) => <>
              {LIVE_MODULES.map((m) => (
                <Link key={m.key} to={`/${m.key}`} className="dd-item live" onClick={close}>
                  <span className="ic"><m.icon size={17} /></span>
                  <span><b>{m.name}</b><span>{m.desc}</span></span>
                </Link>))}
              <div className="dd-sep" />
              <Link to="/modules" className="dd-item" onClick={close}><span className="ic"><LayoutGrid size={17} /></span><span><b>All modules</b><span>{PLANNED_MODULES.length ? `${PLANNED_MODULES.length} modules planned` : `${LIVE_MODULES.length} modules live`}</span></span></Link>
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
            {inPollination && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><Flower2 size={15} />Pollination</span>
              <Tab to="/pollination" end icon={<LayoutDashboard size={15} />}>Dashboard</Tab>
              <Tab to="/map" icon={<MapIcon size={15} />}>Block map</Tab>
              <Tab to="/pollination/observations" icon={<Images size={15} />}>Captures</Tab>
              <Tab to="/pollination/census" icon={<ClipboardList size={15} />}>Field census</Tab>
            </>}
            {inLearning && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><Brain size={15} />Self-Learning</span>
              <Tab to="/learning" end icon={<LayoutDashboard size={15} />}>Yield &amp; DRIS</Tab>
            </>}
            {inSimulator && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><FlaskConical size={15} />Simulator</span>
              <Tab to="/simulator" end icon={<LayoutDashboard size={15} />}>What-if scenarios</Tab>
            </>}
            {inInspection && <>
              <span className="tab-module" style={{ marginLeft: 8 }}><ScanSearch size={15} />Inspection</span>
              <Tab to="/inspection" end icon={<LayoutDashboard size={15} />}>Priority &amp; inspections</Tab>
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
            {can("field", "admin") && inPollination && <Link to="/pollination/capture" className="btn primary sm"><Camera size={15} />New capture</Link>}
          </nav>
        )}
      </header>
      <main className="content"><Outlet /></main>
    </div>
  );
}
