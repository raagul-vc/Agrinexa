import { Link, useLocation } from "react-router-dom";
import { ArrowLeft, Database, Timer } from "lucide-react";
import { MODULES } from "../Shell";
import { PageHead } from "../ui";

const NEEDS: Record<string, string[]> = {
  learning: ["Block yield history", "Fertiliser and treatment records", "Verified field feedback"],
  simulator: ["Validated yield model (Module 2)", "Fertiliser / irrigation records"],
  inspection: ["Block boundary maps", "Worker photos and field reports", "Approval workflow"],
  network: ["Field sensors or edge devices", "Participating estates", "Offline sync"],
};

export default function ComingSoon() {
  const key = useLocation().pathname.split("/")[1];
  const m = MODULES.find((x) => x.key === key) ?? MODULES[1];
  return (
    <div className="grid" style={{ gap: 20, maxWidth: 820 }}>
      <PageHead eyebrow={<>Module {m.n}</>} title={m.name} sub={m.desc} actions={<Link to="/modules" className="btn"><ArrowLeft size={15} />All modules</Link>} />
      <section className="card card-pad" style={{ display: "flex", gap: 16, alignItems: "center" }}>
        <div className="icon-disc accent"><Timer size={20} /></div>
        <div><h3 style={{ fontSize: 16 }}>Planned</h3></div>
      </section>
      <section className="card card-pad">
        <h3 style={{ fontSize: 15, display: "flex", gap: 8, alignItems: "center" }}><Database size={16} />Required data</h3>
        <ul style={{ margin: "12px 0 0", paddingLeft: 18, display: "grid", gap: 6 }}>{(NEEDS[m.key] ?? []).map((n) => <li key={n}>{n}</li>)}</ul>
      </section>
    </div>
  );
}
