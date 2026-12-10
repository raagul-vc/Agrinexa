import { useEffect, useState } from "react";
import { FlaskConical, Loader2 } from "lucide-react";
import { api } from "../../api";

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

/* The one-off "Male / female check" card was removed: every analysis now goes through New capture
   (Estate + Block + Palm ID) so its results are saved automatically. */
