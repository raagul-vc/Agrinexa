import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BadgeCheck, CalendarDays, Check, Loader2, MapPin, PartyPopper, SkipForward } from "lucide-react";
import { api, type Detection } from "../../api";
import { useToast } from "../../state";
import { AuthImg, Card, Empty, PageHead, Spinner, fmtDate, human, pct } from "../../ui";

type Item = Detection & { observation_id: number; estate: string; block: string; palm: string | null; observed_on: string };
type Queue = { remaining: number; items: Item[]; labels: string[]; stages: string[] };
const HELP: Record<string, string> = {
  male_inflorescence: "Finger-like spikelets", female_inflorescence: "Spiny bracts, stigmas", inflorescence_unsure: "Inflorescence, sex unclear",
  young_bunch: "Developing fruit bunch", abnormal_bunch: "Diseased / irregular bunch", dried_or_rotten_inflorescence: "Old, dried or rotting",
  not_inflorescence: "False detection", not_sure: "Cannot tell",
};

export default function Review() {
  const toast = useToast();
  const [q, setQ] = useState<Queue | null>(null); const [err, setErr] = useState<string | null>(null);
  const [idx, setIdx] = useState(0); const [label, setLabel] = useState<string | null>(null); const [stage, setStage] = useState<string | null>(null);
  const [clear, setClear] = useState(true); const [notes, setNotes] = useState(""); const [busy, setBusy] = useState(false); const [done, setDone] = useState(0);
  const load = useCallback(() => api<Queue>("/api/feature1/review-queue?limit=25").then((d) => { setQ(d); setIdx(0); }).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const item = q?.items[idx];
  const reset = () => { setLabel(null); setStage(null); setClear(true); setNotes(""); };
  const next = () => { reset(); if (q && idx + 1 < q.items.length) setIdx(idx + 1); else load(); };
  const save = useCallback(async () => {
    if (!item || !label || busy) return;
    setBusy(true);
    try { await api(`/api/feature1/detections/${item.id}/review`, { method: "PUT", json: { label, stage, image_clear: clear, notes } });
      setDone((d) => d + 1); toast("Saved"); next(); } catch (e: any) { toast(e.message, true); }
    setBusy(false);
  }, [item, label, stage, clear, notes, busy]); // eslint-disable-line
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (!q || (e.target as HTMLElement).tagName === "INPUT") return;
      const n = Number(e.key); if (n >= 1 && n <= q.labels.length) setLabel(q.labels[n - 1]);
      if (e.key === "Enter") save();
    };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, [q, save]);

  if (err) return <Card><Empty title="Could not load the review queue">{err}</Empty></Card>;
  if (!q) return <Spinner />;
  const total = q.remaining + done;
  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead eyebrow={<><BadgeCheck size={14} />Pollination Intelligence</>} title="Expert review"
        sub="Confirm what each AI detection really shows. Your labels become the training data for the next, better model." />
      <div className="card card-pad" style={{ display: "flex", gap: 18, alignItems: "center", flexWrap: "wrap" }}>
        <div style={{ flex: 1, minWidth: 220 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }} className="small"><b>{done} reviewed this session</b><span className="muted">{q.remaining} remaining</span></div>
          <div className="progress" style={{ marginTop: 8 }}><i style={{ width: `${total ? (done / total) * 100 : 0}%` }} /></div>
        </div>
        <span className="muted small">Shortcuts: <b>1–{q.labels.length}</b> choose · <b>Enter</b> save</span>
      </div>
      {!item ? <Card><Empty title="All caught up" icon={<PartyPopper size={22} />}>There are no detections waiting for your review.</Empty></Card> : (
        <div className="review">
          <section className="card card-pad">
            <AuthImg className="big-img" src={`/api/feature1/detections/${item.id}/crop`} alt="Detection to review" />
            <div style={{ display: "flex", gap: 14, flexWrap: "wrap", marginTop: 12 }} className="small muted">
              <span><MapPin size={13} /> {item.estate} · Block {item.block}{item.palm ? ` · ${item.palm}` : ""}</span>
              <span><CalendarDays size={13} /> {fmtDate(item.observed_on)}</span>
              <span>AI confidence <b style={{ color: "var(--ink)" }}>{pct(item.score)}</b></span>
              <Link to={`/pollination/observations/${item.observation_id}`}>Open capture #{item.observation_id}</Link>
            </div>
          </section>
          <section className="card card-pad grid" style={{ gap: 16, alignContent: "start" }}>
            <div><b>What does this show?</b>
              <div className="choice-grid" style={{ marginTop: 10 }}>
                {q.labels.map((l, i) => (
                  <button key={l} type="button" className={`choice${label === l ? " on" : ""}`} onClick={() => setLabel(l)}>
                    <span><span style={{ display: "block" }}>{human(l).replace(/^./, (c) => c.toUpperCase())}</span><span className="muted small">{HELP[l]}</span></span><kbd>{i + 1}</kbd>
                  </button>))}
              </div></div>
            <div><b>Stage</b> <span className="muted small">(if it is an inflorescence)</span>
              <div className="seg" style={{ marginTop: 8, flexWrap: "wrap" }}>{q.stages.map((s) => <button key={s} className={stage === s ? "on" : ""} onClick={() => setStage(stage === s ? null : s)}>{human(s)}</button>)}</div></div>
            <label style={{ display: "flex", gap: 8, alignItems: "center" }}><input type="checkbox" checked={clear} onChange={(e) => setClear(e.target.checked)} />Image is clear enough to judge</label>
            <label className="field"><span>Notes</span><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} placeholder="Optional" /></label>
            <div className="actions">
              <button className="btn primary" disabled={!label || busy} onClick={save}>{busy ? <Loader2 size={16} className="spin" /> : <Check size={16} />}Save & next</button>
              <button className="btn ghost" onClick={next}><SkipForward size={16} />Skip</button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
