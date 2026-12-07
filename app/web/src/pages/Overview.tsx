import { Link } from "react-router-dom";
import { ArrowRight, LayoutGrid } from "lucide-react";
import { LIVE_MODULES, PLANNED_MODULES } from "../Shell";
import { PageHead } from "../ui";

export default function Modules() {
  return (
    <div className="grid" style={{ gap: 22 }}>
      <PageHead eyebrow={<><LayoutGrid size={14} />Platform</>} title="Modules"
        sub="Pollination signals feed the Self-Learning block analytics; its evaluated yield models power the Scenario Simulator; Modules 1–2 evidence ranks field inspections; and the Plantation Network compares estates, learns across them and packages models for field devices." />
      <div className="grid g-3">
        {LIVE_MODULES.map((m) => (
          <Link key={m.key} to={`/${m.key}`} className="card module live">
            <span className="badge num-badge good"><span className="dot" />Live</span>
            <div className="mi"><m.icon size={21} /></div>
            <h3>{m.name}</h3>
            <p>{m.desc}</p>
            <span className="strong" style={{ color: "var(--brand-2)", display: "flex", alignItems: "center", gap: 6, fontSize: 13.5 }}>
              Open <ArrowRight size={15} /></span>
          </Link>
        ))}
      </div>
      {PLANNED_MODULES.length > 0 && <>
        <h3 className="muted" style={{ fontSize: 14, margin: "6px 0 -8px" }}>Roadmap</h3>
        <div className="grid g-3">
          {PLANNED_MODULES.map((m) => (
            <Link key={m.key} to={`/${m.key}`} className="card module" style={{ opacity: 0.8 }}>
              <div className="mi"><m.icon size={21} /></div>
              <h3>{m.name}</h3>
              <p>{m.desc}</p>
            </Link>
          ))}
        </div>
      </>}
    </div>
  );
}
