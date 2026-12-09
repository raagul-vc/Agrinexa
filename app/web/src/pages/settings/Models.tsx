import { useEffect, useState } from "react";
import { CheckCircle2, ChevronDown, Cpu, Download, GitBranch, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { api, download, type ModelInfo } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, ErrorBox, Modal, PageHead, Spinner, fmt, fmtDate, pct } from "../../ui";
import { SexModelFacts, type SexModel } from "../pollination/SexCheck";

/** Stage-2 female / male classifier that runs automatically on every capture. Accuracy and limits shown here. */
function SexModelCard() {
  const { data, error } = useLoad(() => api<SexModel>("/api/feature1/sex-model"), []);
  return (
    <Card title={<span>Stage-2 female / male classifier {data && <span className="muted small">· {data.name}</span>}</span>} icon={<Cpu size={16} />}>
      {error ? <div className="muted small">Not installed on this server ({error}). Captures are still counted; no female / male split is saved.</div>
        : !data ? <Spinner /> : <div data-testid="sex-model-facts"><SexModelFacts m={data} /></div>}
    </Card>
  );
}

type MV = { id: number; name: string; lifecycle: string; live: boolean; metrics: Record<string, any>; notes: string; created_at: string; activated_at: string | null; has_files: boolean };
type Job = { id: number; status: string; stage: string; run_name: string; data_summary: any; recipe: any; error: string | null; created_at: string; finished_at: string | null; model_version_id: number | null };
type Ready = { eligible_images: number; minimum_required: number; ready: boolean; flower_boxes: number; rejected_boxes: number; by_split: Record<string, number>; excluded: Record<string, number>; job_running: boolean; rules: string[] };

const LIFE: Record<string, string> = { active: "good", candidate: "info", retired: "" };

export default function Models() {
  const { can } = useAuth(); const toast = useToast(); const admin = can("admin");
  const { data: m, error } = useLoad(() => api<ModelInfo>("/api/feature1/model"), []);
  const versions = useLoad(() => api<MV[]>("/api/feature1/models"), []);
  const ready = useLoad(() => (admin ? api<Ready>("/api/feature1/retrain/readiness") : Promise.resolve(null)), [admin]);
  const jobs = useLoad(() => (admin ? api<Job[]>("/api/feature1/retrain/jobs") : Promise.resolve([])), [admin]);
  const [tech, setTech] = useState(false); const [cmp, setCmp] = useState<MV | null>(null); const [note, setNote] = useState("");
  const [aug, setAug] = useState("basic"); const [busy, setBusy] = useState(false);
  const running = (jobs.data ?? []).some((j) => j.status === "running" || j.status === "queued");
  useEffect(() => { if (!running) return; const t = setInterval(() => { jobs.reload(); versions.reload(); }, 8000); return () => clearInterval(t); }, [running]); // eslint-disable-line
  if (error) return <ErrorBox msg={error} />;
  if (!m) return <Spinner />;
  const x = m.metrics; const live = versions.data?.find((v) => v.live);
  const row = (k: string, f: (v: any) => string, a?: Record<string, any>, b?: Record<string, any>) =>
    <tr key={k}><td>{k}</td><td className="num">{a ? f(a) : "–"}</td><td className="num strong">{b ? f(b) : "–"}</td></tr>;
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><Cpu size={14} />Settings</>} title="AI models" />
      <SexModelCard />
      <section className="card">
        <div className="card-head"><h3><Cpu size={16} />{m.name}</h3><span className="badge good"><span className="dot" />Live</span></div>
        <div className="card-body grid" style={{ gap: 18 }}>
          <div className="grid g-3">
            <div className="wx-stat"><span>Photo detection F1</span><b className="num">{pct(x.image_presence_f1)}</b><span>CI {pct(x.image_presence_f1_ci95?.[0])}–{pct(x.image_presence_f1_ci95?.[1])}</span></div>
            <div className="wx-stat"><span>Video count exact</span><b className="num">{pct(x.tree_count_exact)}</b><span>{pct(x.tree_count_within_1)} within ±1</span></div>
            <div className="wx-stat"><span>Video count MAE</span><b className="num">{fmt(x.tree_count_mae, 2)}</b><span>baseline: {fmt(x.baseline_always_zero_mae, 2)}</span></div>
          </div>
          {x.local_holdout?.available && <div className="notice"><CheckCircle2 size={16} /><span>Local holdout ({x.local_holdout.images} photos): photo F1 {pct(x.local_holdout.image?.f1)}, box F1 {pct(x.local_holdout.box?.f1)}.</span></div>}
          <button className="btn ghost" style={{ justifySelf: "start" }} onClick={() => setTech(!tech)} aria-expanded={tech}>
            <ChevronDown size={16} style={{ transform: tech ? "rotate(180deg)" : undefined }} />Technical details</button>
          {tech && <div className="grid" style={{ gap: 14 }}>
            <div className="grid g-2">
              <dl className="kv"><dt>Model</dt><dd>{m.name}</dd><dt>Box AP50</dt><dd>{fmt(x.box_ap50, 3)}</dd>
                <dt>Box P / R / F1</dt><dd>{fmt(x.box_precision, 2)} / {fmt(x.box_recall, 2)} / {fmt(x.box_f1, 2)}</dd><dt>Evaluation</dt><dd>{x.source}</dd></dl>
              <pre className="small" style={{ margin: 0, background: "var(--surface-2)", padding: 12, borderRadius: 10, overflow: "auto" }}>{JSON.stringify(m.settings, null, 2)}{"\n"}sha256 {m.checkpoint_sha256}</pre>
            </div>
            {m.limitations.length > 0 && <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>{m.limitations.map((l) => <li key={l}>{l}</li>)}</ul>}
          </div>}
        </div>
      </section>

      <Card title="Model versions" icon={<GitBranch size={16} />} pad={false}>
        {!versions.data ? <Spinner /> : <div className="table-wrap"><table className="t">
          <thead><tr><th>Version</th><th>Status</th><th>Photo F1</th><th>Box F1</th><th>Video exact</th><th>Local test F1</th><th>Created</th><th /></tr></thead>
          <tbody>{versions.data.map((v) => (
            <tr key={v.id}><td><b>{v.name}</b>{v.live && <span className="badge good" style={{ marginLeft: 8 }}><span className="dot" />Live</span>}</td>
              <td><span className={`badge ${LIFE[v.lifecycle] ?? ""}`} style={{ textTransform: "capitalize" }}>{v.lifecycle}</span></td>
              <td className="num">{pct(v.metrics.image_presence_f1)}</td><td className="num">{pct(v.metrics.box_f1)}</td><td className="num">{pct(v.metrics.tree_count_exact)}</td>
              <td className="num">{v.metrics.local_holdout?.available ? pct(v.metrics.local_holdout.image?.f1) : "–"}</td><td>{fmtDate(v.created_at)}</td>
              <td>{admin && !v.live && v.has_files && <button className="btn sm" onClick={() => { setCmp(v); setNote(""); }}>{v.lifecycle === "candidate" ? "Review & activate" : "Roll back to this"}</button>}</td></tr>))}</tbody></table></div>}
      </Card>

      {admin && <Card title="Retraining" icon={<Sparkles size={16} />} right={<button className="btn ghost sm" onClick={() => { ready.reload(); jobs.reload(); }}><RefreshCw size={14} />Refresh</button>}>
        {!ready.data ? <Spinner /> : <div className="grid" style={{ gap: 14 }}>
          <div className="grid g-4" style={{ gap: 10 }}>
            <div className="wx-stat"><span>Expert-verified photos</span><b className="num">{ready.data.eligible_images} / {ready.data.minimum_required}</b><span>required</span></div>
            <div className="wx-stat"><span>Confirmed inflorescences</span><b className="num">{ready.data.flower_boxes}</b><span>{ready.data.rejected_boxes} rejected</span></div>
            <div className="wx-stat"><span>Split (train / val / test)</span><b className="num">{ready.data.by_split.train} / {ready.data.by_split.val} / {ready.data.by_split.test}</b><span>by palm</span></div>
            <div className="wx-stat"><span>Excluded</span><b className="num">{Object.values(ready.data.excluded).reduce((a, b) => a + b, 0)}</b><span>captures</span></div>
          </div>
          {Object.keys(ready.data.excluded).length > 0 && <div className="small muted">Excluded: {Object.entries(ready.data.excluded).map(([k, v]) => `${k} (${v})`).join(" · ")}</div>}
          <div className="actions" style={{ alignItems: "center" }}>
            <div className="seg"><button className={aug === "basic" ? "on" : ""} onClick={() => setAug("basic")}>Standard training</button><button className={aug === "strong" ? "on" : ""} onClick={() => setAug("strong")}>Strong augmentation</button></div>
            <button className="btn primary" disabled={!ready.data.ready || ready.data.job_running || busy} onClick={async () => {
              setBusy(true);
              try { await api("/api/feature1/retrain", { method: "POST", json: { aug, epochs: 8 } }); toast("Retraining started – this takes 1–2 hours"); jobs.reload(); ready.reload(); }
              catch (e: any) { toast(e.message, true); } setBusy(false);
            }}>{busy ? <Loader2 size={15} className="spin" /> : <Sparkles size={15} />}Start retraining</button>
            {!ready.data.ready && <span className="muted small">Needs {ready.data.minimum_required - ready.data.eligible_images} more expert-verified photos.</span>}
          </div>
          {(jobs.data ?? []).length > 0 && <div className="table-wrap"><table className="t"><thead><tr><th>Job</th><th>Status</th><th>Stage</th><th>Photos</th><th>Started</th><th>Result</th></tr></thead>
            <tbody>{jobs.data!.map((j) => <tr key={j.id}><td>#{j.id} {j.run_name}</td>
              <td><span className={`badge ${j.status === "done" ? "good" : j.status === "failed" ? "bad" : "info"}`}>{j.status === "running" && <Loader2 size={11} className="spin" />}{j.status}</span></td>
              <td>{j.stage}</td><td className="num">{j.data_summary?.eligible_images}</td><td>{fmtDate(j.created_at)}</td>
              <td className="small">{j.error ? <span style={{ color: "var(--bad)" }}>{j.error.slice(0, 80)}</span> : j.model_version_id ? "candidate ready – review above" : "–"}</td></tr>)}</tbody></table></div>}
        </div>}
      </Card>}

      {admin && <Card title="Data exports" sub="for model retraining and analysis">
        <div className="actions">
          <button className="btn" onClick={() => download("/api/feature1/export/reviews.csv", "feature1_reviews.csv").catch((e) => toast(e.message, true))}><Download size={16} />Expert reviews (CSV)</button>
          <button className="btn" onClick={() => download("/api/feature1/census/export.csv", "feature1_census.csv").catch((e) => toast(e.message, true))}><Download size={16} />Field census (CSV)</button>
        </div></Card>}

      {cmp && <Modal title={cmp.lifecycle === "candidate" ? "Activate candidate model" : "Roll back to this model"} onClose={() => setCmp(null)}>
        <div className="grid" style={{ gap: 14 }}>
          <p className="small muted" style={{ margin: 0 }}>Same fixed test set for both. New captures will use the activated model; earlier results keep the model they were analysed with.</p>
          <table className="t"><thead><tr><th>Metric</th><th>Live: {live?.name ?? "–"}</th><th>{cmp.name}</th></tr></thead><tbody>
            {row("Photo F1", (v) => pct(v.image_presence_f1), live?.metrics, cmp.metrics)}
            {row("Box F1", (v) => pct(v.box_f1), live?.metrics, cmp.metrics)}
            {row("Box AP50", (v) => fmt(v.box_ap50, 3), live?.metrics, cmp.metrics)}
            {row("Video count exact", (v) => pct(v.tree_count_exact), live?.metrics, cmp.metrics)}
            {row("Video count error (lower is better)", (v) => fmt(v.tree_count_mae, 2), live?.metrics, cmp.metrics)}
            {row("Your estate's held-out photos F1", (v) => (v.local_holdout?.available ? pct(v.local_holdout.image?.f1) : "–"), live?.metrics, cmp.metrics)}
          </tbody></table>
          <label className="field"><span>Reason (saved in the audit log)</span><input className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} placeholder="e.g. better on our estate photos" /></label>
          <div className="actions"><button className="btn primary" onClick={async () => {
            try { await api(`/api/feature1/models/${cmp.id}/activate`, { method: "POST", json: { confirm: true, note } }); toast("Model activated"); setCmp(null); versions.reload(); window.location.reload(); }
            catch (e: any) { toast(e.message, true); }
          }}>Confirm and activate</button><button className="btn ghost" onClick={() => setCmp(null)}>Cancel</button></div>
        </div></Modal>}
    </div>
  );
}
