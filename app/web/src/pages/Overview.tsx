import { Link } from "react-router-dom";
import { ArrowRight, LayoutGrid } from "lucide-react";
import { MODULES } from "../Shell";
import { PageHead } from "../ui";

export default function Modules() {
  return (
    <div className="grid" style={{ gap: 22 }}>
      <PageHead eyebrow={<><LayoutGrid size={14} />Platform</>} title="Five modules, one estate map"
        sub="Every module shares the same estates, blocks, users and weather. Each one is released only after its data has been checked, so every number stays real and traceable." />
      <div className="grid g-3">
        {MODULES.map((m) => (
          <Link key={m.key} to={m.live ? "/pollination" : `/${m.key}`} className={`card module${m.live ? " live" : ""}`}>
            <span className={`badge num-badge ${m.live ? "good" : "outline"}`}>{m.live ? <><span className="dot" />Live · prototype</> : "Planned"}</span>
            <div className="mi"><m.icon size={21} /></div>
            <div><div className="muted small strong">Module {m.n}</div><h3>{m.name}</h3></div>
            <p>{m.desc}</p>
            <span className="strong" style={{ color: m.live ? "var(--brand-2)" : "var(--ink-3)", display: "flex", alignItems: "center", gap: 6, fontSize: 13.5 }}>
              {m.live ? "Open module" : "See what it needs"} <ArrowRight size={15} /></span>
          </Link>
        ))}
      </div>
    </div>
  );
}
