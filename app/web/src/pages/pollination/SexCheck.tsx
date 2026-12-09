import { useEffect, useMemo, useRef, useState } from "react";
import { FlaskConical, ImagePlus, Info, Loader2, Trash2 } from "lucide-react";
import { api } from "../../api";
import { Card } from "../../ui";

export type SexResult = { top: string; top_prob: number; sex: "male" | "female" | "other"; probs: Record<string, number>;
  male_prob: number; female_prob: number | null; model: string; status: string };
export type SexModel = { name: string; status: string; classes: string[]; limitations: string[];
  metrics: { source: string; test_n: number; accuracy: number; macro_f1: number; sex_level_accuracy: number | null;
    per_class_f1: Record<string, number> } };

const LABEL: Record<string, string> = { female: "Female", male: "Male (live)", male_dead: "Male (dead / post-anthesis)", other: "Not an inflorescence (bunch)" };
const SHORT: Record<string, string> = { female: "Female", male: "Male", male_dead: "Male (dead)", other: "Bunch" };
const pc = (v: number | null | undefined) => (v == null ? "-" : `${(v * 100).toFixed(1)}%`);
const tone = (s: string) => (s === "female" ? "good" : s === "male" ? "info" : "outline");

/** Small lazy chip under a detection crop: AI male/female suggestion (beta). Hidden when the classifier is not loaded. */
export function SexChip({ detId }: { detId: number }) {
  const [r, setR] = useState<SexResult | null>(null); const [off, setOff] = useState(false);
  useEffect(() => { api<SexResult>(`/api/feature1/detections/${detId}/sex`).then(setR).catch(() => setOff(true)); }, [detId]);
  if (off) return null;
  if (!r) return <span className="badge outline small"><Loader2 size={11} className="spin" /> AI sex…</span>;
  return <span className={`badge ${tone(r.sex)}`} data-testid="sex-chip" style={{ whiteSpace: "normal" }}
    title={`Beta suggestion from ${r.model} - not validated on estate images. ${Object.entries(r.probs).map(([k, v]) => `${LABEL[k] ?? k}: ${pc(v)}`).join(" · ")}`}>
    AI: {SHORT[r.top] ?? r.top} {pc(r.top_prob)}</span>;
}

/** Male / female result saved by the analysis pipeline (Stage-2 classifier) for one detection. */
export function SexBadge({ sex, prob, wholeFrame }: { sex: string; prob?: number | null; wholeFrame?: boolean }) {
  return <span className={`badge ${tone(sex === "male_dead" ? "male" : sex)}`} data-testid="sex-chip" style={{ whiteSpace: "normal" }}
    title={wholeFrame ? "Close-up: the whole photo was classified because the detector drew no box" : "AI male / female classification of this crop"}>
    AI: {SHORT[sex] ?? sex}{prob != null ? ` ${pc(prob)}` : ""}{wholeFrame ? " · whole photo" : ""}</span>;
}

/** Close-up whole-photo Beta fallback shown on ObservationDetail when Stage-1 detector returns 0 boxes. */
export function ObservationSexFallback({ obsId }: { obsId: number }) {
  const [r, setR] = useState<SexResult | null>(null); const [off, setOff] = useState(false);
  useEffect(() => { api<SexResult>(`/api/feature1/observations/${obsId}/sex`).then(setR).catch(() => setOff(true)); }, [obsId]);
  if (off) return null;
  if (!r) return <span className="badge outline small"><Loader2 size={11} className="spin" /> Running close-up Beta check…</span>;
  return (
    <div className="notice" data-testid="obs-sex-fallback" style={{ marginTop: 12, alignItems: "flex-start" }}>
      <FlaskConical size={16} style={{ marginTop: 2, flexShrink: 0 }} />
      <div style={{ display: "grid", gap: 6 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <b>Close-up Beta check (full photo):</b>
          <span className={`badge ${tone(r.sex)}`}>{LABEL[r.top] ?? r.top} · {pc(r.top_prob)}</span>
        </div>
        <div className="small muted">
          Stage-1 trunk detector found 0 canopy boxes (close-up or low-light photos can miss bounding-box thresholds); Stage-2 classifier ({r.model}) checked the full frame:{" "}
          {Object.entries(r.probs).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${SHORT[k] ?? k} ${pc(v)}`).join(" · ")}. Suggestion only — verify in Expert check below.
        </div>
      </div>
    </div>
  );
}

export function SexModelFacts({ m }: { m: SexModel }) {
  const t = m.metrics;
  return (
    <div className="small" style={{ display: "grid", gap: 8 }}>
      <div><b>Measured accuracy</b> <span className="muted">({t.source}, n = {t.test_n})</span></div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <span className="badge info">4-class accuracy {pc(t.accuracy)}</span>
        <span className="badge info">Male vs female {pc(t.sex_level_accuracy)}</span>
        {Object.entries(t.per_class_f1).map(([k, v]) => <span key={k} className="badge outline">F1 {LABEL[k] ?? k}: {v.toFixed(3)}</span>)}
      </div>
      <ul className="muted" style={{ margin: 0, paddingLeft: 18 }}>{m.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
    </div>
  );
}

/** Upload one close-up photo of an inflorescence and get the beta male/female suggestion. The photo is not stored. */
export default function SexCheckCard() {
  const [model, setModel] = useState<SexModel | null>(null); const [unavailable, setUnavailable] = useState(false);
  const [file, setFile] = useState<File | null>(null); const [res, setRes] = useState<SexResult | null>(null);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  useEffect(() => { api<SexModel>("/api/feature1/sex-model").then(setModel).catch(() => setUnavailable(true)); }, []);

  const run = async (f: File) => {
    setFile(f); setRes(null); setErr(null); setBusy(true);
    const fd = new FormData(); fd.append("file", f);
    try { setRes(await api<SexResult>("/api/feature1/sex-classify", { method: "POST", body: fd })); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <Card title={<span style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>Male / female check <span className="badge warn">Beta</span></span>}
      sub="Close-up photo of ONE inflorescence · the photo is not saved" icon={<FlaskConical size={16} />}>
      {unavailable ? <div className="muted small">The male/female classifier is not installed on this server.</div> : (
        <div className="grid" style={{ gap: 14 }} data-testid="sex-check">
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <button type="button" className="btn" onClick={() => input.current?.click()} disabled={busy}>
              {busy ? <Loader2 size={15} className="spin" /> : <ImagePlus size={15} />}{file ? "Check another photo" : "Choose photo"}</button>
            {file && <button type="button" className="btn ghost sm" onClick={() => { setFile(null); setRes(null); setErr(null); }}><Trash2 size={14} />Clear</button>}
            <input ref={input} type="file" accept=".jpg,.jpeg,.png" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) run(f); e.target.value = ""; }} />
          </div>
          {preview && <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "flex-start" }}>
            <img src={preview} alt="Inflorescence to check" style={{ width: 160, maxWidth: "100%", borderRadius: 10, objectFit: "cover" }} />
            <div style={{ minWidth: 0, flex: 1, display: "grid", gap: 8 }}>
              {err && <div className="badge warn" style={{ whiteSpace: "normal" }}>{err}</div>}
              {res && <>
                <div><span className={`badge ${tone(res.sex)}`} style={{ fontSize: 15 }} data-testid="sex-result">{LABEL[res.top] ?? res.top} · {pc(res.top_prob)}</span></div>
                <table className="table small"><tbody>{Object.entries(res.probs).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                  <tr key={k}><td>{LABEL[k] ?? k}</td><td className="num">{pc(v)}</td></tr>))}</tbody></table>
                <div className="muted small"><Info size={12} /> Suggestion only - an agronomist's review is the record.</div>
              </>}
            </div>
          </div>}
          {model && <details><summary className="small" style={{ cursor: "pointer" }}>How reliable is this? ({model.name})</summary>
            <div style={{ marginTop: 8 }}><SexModelFacts m={model} /></div></details>}
        </div>
      )}
    </Card>
  );
}
