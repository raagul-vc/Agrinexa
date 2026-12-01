import { useState } from "react";
import { ChevronDown, Cpu, Download, ShieldAlert } from "lucide-react";
import { api, download, type ModelInfo } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, ErrorBox, PageHead, Spinner, fmt, pct } from "../../ui";

export default function Models() {
  const { can } = useAuth(); const toast = useToast();
  const { data: m, error } = useLoad(() => api<ModelInfo>("/api/feature1/model"), []);
  const [tech, setTech] = useState(false);
  if (error) return <ErrorBox msg={error} />;
  if (!m) return <Spinner />;
  const x = m.metrics;
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><Cpu size={14} />Settings</>} title="AI models" sub="What each model does, how well it was measured, and where it should not be trusted." />
      <section className="card">
        <div className="card-head"><h3><Cpu size={16} />Inflorescence detector <span className="sub">· Pollination Intelligence</span></h3><span className="proto">Prototype</span></div>
        <div className="card-body grid" style={{ gap: 18 }}>
          <p style={{ margin: 0 }}>Finds visible oil palm inflorescences in phone photos, and counts them per palm in videos. Tested on 57 palms it had never seen:</p>
          <div className="grid g-3">
            <div className="wx-stat"><span>Finds the inflorescence in a photo</span><b className="num">≈ {pct(x.image_presence_f1)}</b><span>F1, range {pct(x.image_presence_f1_ci95?.[0])}–{pct(x.image_presence_f1_ci95?.[1])}</span></div>
            <div className="wx-stat"><span>Video count exactly right</span><b className="num">{pct(x.tree_count_exact)}</b><span>{pct(x.tree_count_within_1)} within ±1</span></div>
            <div className="wx-stat"><span>Average count error per palm</span><b className="num">{fmt(x.tree_count_mae, 2)}</b><span>"always zero" guess: {fmt(x.baseline_always_zero_mae, 2)}</span></div>
          </div>
          <div className="notice amber"><ShieldAlert size={16} /><div><b>Known limitations</b><ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{m.limitations.map((l) => <li key={l}>{l}</li>)}</ul></div></div>
          <button className="btn ghost" style={{ justifySelf: "start" }} onClick={() => setTech(!tech)} aria-expanded={tech}>
            <ChevronDown size={16} style={{ transform: tech ? "rotate(180deg)" : undefined }} />Technical details</button>
          {tech && <div className="grid g-2">
            <dl className="kv"><dt>Model</dt><dd>{m.name}</dd><dt>Box AP50</dt><dd>{fmt(x.box_ap50, 3)}</dd>
              <dt>Box P / R / F1</dt><dd>{fmt(x.box_precision, 2)} / {fmt(x.box_recall, 2)} / {fmt(x.box_f1, 2)}</dd><dt>Evaluation</dt><dd>{x.source}</dd></dl>
            <pre className="small" style={{ margin: 0, background: "var(--surface-2)", padding: 12, borderRadius: 10, overflow: "auto" }}>{JSON.stringify(m.settings, null, 2)}{"\n"}sha256 {m.checkpoint_sha256}</pre>
          </div>}
        </div>
      </section>
      {can("admin") && <Card title="Data exports" sub="for model retraining and analysis">
        <div className="actions">
          <button className="btn" onClick={() => download("/api/feature1/export/reviews.csv", "feature1_reviews.csv").catch((e) => toast(e.message, true))}><Download size={16} />Expert reviews (CSV)</button>
          <button className="btn" onClick={() => download("/api/feature1/census/export.csv", "feature1_census.csv").catch((e) => toast(e.message, true))}><Download size={16} />Field census (CSV)</button>
        </div></Card>}
    </div>
  );
}
