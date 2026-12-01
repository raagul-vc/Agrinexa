import { Link, useLocation } from "react-router-dom";
import { ArrowLeft, Database, ShieldCheck, Timer } from "lucide-react";
import { MODULES } from "../Shell";
import { PageHead } from "../ui";

const NEEDS: Record<string, string[]> = {
  learning: ["Block yield history (have: 13 years, 42 blocks)", "Fertiliser and treatment records", "Verified field feedback from recommendations"],
  simulator: ["Validated yield model from Module 2", "Fertiliser / irrigation history", "LLM access for plain-language explanations"],
  inspection: ["Block boundary maps", "Worker photos and voice reports", "Approval workflow and roles"],
  network: ["Sensors or edge devices in the field", "Several participating estates", "Offline sync design"],
};

export default function ComingSoon() {
  const key = useLocation().pathname.split("/")[1];
  const m = MODULES.find((x) => x.key === key) ?? MODULES[1];
  return (
    <div className="grid" style={{ gap: 20, maxWidth: 860 }}>
      <PageHead eyebrow={<>Module {m.n}</>} title={m.name} sub={m.desc} actions={<Link to="/modules" className="btn"><ArrowLeft size={15} />All modules</Link>} />
      <section className="card card-pad" style={{ display: "flex", gap: 18, alignItems: "center" }}>
        <div className="icon-disc accent"><Timer size={22} /></div>
        <div><h3 style={{ fontSize: 16 }}>Planned – not started yet</h3>
          <p className="muted" style={{ margin: "4px 0 0" }}>Modules are built one at a time, and only after their data has been checked. This keeps every number on the platform real and traceable.</p></div>
      </section>
      <div className="grid g-2">
        <section className="card card-pad"><h3 style={{ fontSize: 15, display: "flex", gap: 8, alignItems: "center" }}><Database size={16} />Data needed before development</h3>
          <ul style={{ margin: "12px 0 0", paddingLeft: 18, display: "grid", gap: 6 }}>{(NEEDS[m.key] ?? []).map((n) => <li key={n}>{n}</li>)}</ul></section>
        <section className="card card-pad"><h3 style={{ fontSize: 15, display: "flex", gap: 8, alignItems: "center" }}><ShieldCheck size={16} />How it will plug in</h3>
          <p className="muted" style={{ margin: "12px 0 0" }}>It will use the same estates, blocks, users, weather and data records you already manage here – no duplicate setup.</p></section>
      </div>
    </div>
  );
}
