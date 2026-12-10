import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, BadgeCheck, CalendarDays, CheckCircle2, Clock, Flower2, Loader2, MapPin, RefreshCw, TriangleAlert, User } from "lucide-react";
import { api, blobUrl, type Observation } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { AuthImg, Card, DataBadge, Empty, ErrorBox, PageHead, Spinner, StatusBadge, fmtDate, pct } from "../../ui";
import { ObservationSexFallback, SexBadge, SexChip } from "./SexCheck";
import { SOURCE_LABEL } from "../../api";

function Viewer({ o }: { o: Observation }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [url, setUrl] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  useEffect(() => { blobUrl(`/api/feature1/observations/${o.id}/media`).then(setUrl).catch((e) => setErr(e.message)); }, [o.id]);
  useEffect(() => {
    if (!url || o.media_kind !== "image" || !ref.current) return;
    const img = new Image(); img.src = url;
    img.decode().then(() => {
      const c = ref.current!; c.width = img.naturalWidth; c.height = img.naturalHeight;
      const g = c.getContext("2d")!; g.drawImage(img, 0, 0);
      const lw = Math.max(3, c.width / 180); const col = getComputedStyle(document.documentElement).getPropertyValue("--box").trim() || "#e3197a";
      g.lineWidth = lw; g.font = `600 ${lw * 5.2}px Inter Variable, system-ui`;
      (o.detections ?? []).forEach((d, i) => {
        const [x1, y1, x2, y2] = d.box; g.strokeStyle = col; g.strokeRect(x1, y1, x2 - x1, y2 - y1);
        const t = `${i + 1}  ${pct(d.score)}`; const tw = g.measureText(t).width + lw * 3; const th = lw * 7.5;
        g.fillStyle = col; g.fillRect(x1 - lw / 2, Math.max(0, y1 - th), tw, th); g.fillStyle = "#fff"; g.fillText(t, x1 + lw, Math.max(th - lw * 2, y1 - lw * 2));
      });
    }).catch(() => setErr("Image could not be displayed"));
  }, [url, o]);
  if (err) return <div className="viewer"><span className="muted">{err}</span></div>;
  if (!url) return <div className="viewer"><Loader2 className="spin" color="#fff" /></div>;
  return <div className="viewer">{o.media_kind === "video" ? <video src={url} controls playsInline /> : <canvas ref={ref} aria-label="Photo with detected inflorescences" />}</div>;
}

export default function ObservationDetail() {
  const { id } = useParams(); const { can, user } = useAuth(); const toast = useToast();
  const { data: o, error, reload } = useLoad(() => api<Observation>(`/api/feature1/observations/${id}`), [id]);
  const pending = o && (o.status === "queued" || o.status === "processing");
  useEffect(() => { if (!pending) return; const t = setTimeout(reload, 2500); return () => clearTimeout(t); }, [pending, o]); // eslint-disable-line
  const mine = o?.observation_reviews?.find((r) => r.reviewer_id === user?.id);
  const [missed, setMissed] = useState(""); const [verified, setVerified] = useState(""); const [comment, setComment] = useState("");
  useEffect(() => { setMissed(String(mine?.missed_inflorescences ?? 0)); setVerified(mine?.verified_count == null ? "" : String(mine.verified_count)); setComment(mine?.comment ?? ""); }, [mine?.missed_inflorescences, mine?.verified_count, mine?.comment]);
  if (error) return <ErrorBox msg={error} />;
  if (!o) return <Spinner />;
  const dets = o.detections ?? [];
  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead eyebrow={<Link to="/pollination/observations" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}><ArrowLeft size={14} />Observations</Link>}
        title={<span style={{ display: "inline-flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>Observation #{o.id} <StatusBadge s={o.status} /> <DataBadge c={o.data_class} />
          {o.source && <span className="badge info" data-testid="source-badge">{SOURCE_LABEL[o.source] ?? o.source}{o.device_id ? ` · ${o.device_id}` : ""}</span>}</span>}
        sub={<span style={{ display: "inline-flex", gap: 16, flexWrap: "wrap" }}>
          <span><MapPin size={13} /> {o.estate} · Block {o.block}{o.palm ? ` · Palm ${o.palm}` : ""}</span>
          <span><CalendarDays size={13} /> {fmtDate(o.observed_on)}</span><span><User size={13} /> {o.uploaded_by}</span></span>}
 />

      <div className="grid g-side">
        <Card pad={false}><div style={{ padding: 14 }}><Viewer o={o} /></div></Card>
        <div className="grid" style={{ gap: 18, alignContent: "start" }}>
          <section className="card card-pad">
            {pending ? <div style={{ display: "flex", gap: 14, alignItems: "center" }}><Loader2 className="spin" size={28} color="var(--brand-2)" />
              <div><b style={{ fontSize: 16 }}>Analysing {o.media_kind}…</b><div className="muted small">This page updates automatically.</div></div></div>
              : o.status === "failed" ? <div style={{ display: "flex", gap: 12 }}><TriangleAlert color="var(--bad)" />
                <div><b>Analysis failed</b><div className="muted small">{o.error}</div>
                  {can("admin") && <button className="btn sm" style={{ marginTop: 10 }} onClick={() => api(`/api/feature1/observations/${o.id}/reprocess`, { method: "POST" }).then(() => { toast("Queued again"); reload(); }).catch((e) => toast(e.message, true))}><RefreshCw size={14} />Retry</button>}</div></div>
              : <div style={{ display: "flex", gap: 16, alignItems: "center" }}>
                  <div className="icon-disc"><Flower2 size={24} /></div>
                  <div><div style={{ fontSize: 46, lineHeight: 1 }} className="num serif">{o.flower_count}</div>
                    <div className="muted">inflorescence{o.flower_count === 1 ? "" : "s"} detected {o.media_kind === "video" ? "on this palm" : "in this photo"}</div></div>
                </div>}
            {o.status === "done" && o.female_count != null && (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12 }} data-testid="sex-counts">
                <span className="badge good">Female {o.female_count}</span>
                <span className="badge info">Male {o.male_count ?? 0}</span>
                <span className="badge outline">Dead male {o.male_dead_count ?? 0}</span>
                {o.sex_ratio_female_pct != null && <span className="badge brand">{o.sex_ratio_female_pct}% female</span>}
              </div>)}
            {o.status === "done" && <div style={{ marginTop: 14, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              <span className="badge good" data-testid="saved-badge"><CheckCircle2 size={13} /> Saved automatically</span>
              <span className="muted small" style={{ display: "inline-flex", gap: 6, alignItems: "center" }}><Clock size={13} />Analysed in {o.processing_seconds?.toFixed(1)} s</span></div>}
            {o.status === "done" && <div className="muted small" style={{ marginTop: 6 }}>Capture, palm link and AI counts are stored – no save step needed. They already count in the Pollination dashboard, Block Solutions (M3) and Inspection priorities (M4).</div>}
            {pending && <div className="muted small" style={{ marginTop: 10 }}>Results will be saved automatically when analysis finishes.</div>}
            {o.notes && <><div className="divider" /><div className="small"><b>Notes</b><div className="muted">{o.notes}</div></div></>}
          </section>
        </div>
      </div>

      <Card title="Detections" sub={`${dets.length} found`} icon={<Flower2 size={16} />}>
        {o.status !== "done" ? <Empty title="Results appear after analysis" /> : !dets.length ? (
          <>
            <Empty title="No inflorescences detected" />
            {o.media_kind === "image" && o.sex_model == null && <ObservationSexFallback obsId={o.id} />}
          </>
        ) : (
          <div className="gallery">{dets.map((d, i) => (
            <div key={d.id} className="gtile">
              <AuthImg src={`/api/feature1/detections/${d.id}/crop`} alt={`Detection ${i + 1}`} />
              <div className="meta"><b>#{i + 1}</b><span className="muted">{pct(d.score)} confidence</span></div>
              <div style={{ padding: "0 10px 10px" }}>{d.predicted_sex
                ? <SexBadge sex={d.predicted_sex} prob={d.predicted_sex_prob} wholeFrame={d.whole_frame} /> : <SexChip detId={d.id} />}</div>
            </div>))}</div>
        )}
      </Card>

      {o.status === "done" && can("agronomist", "admin") && (
        <Card title="Expert check of this capture" icon={<BadgeCheck size={16} />}>
          <form className="grid" style={{ gap: 14 }} onSubmit={async (e) => {
            e.preventDefault();
            try { await api(`/api/feature1/observations/${o.id}/review`, { method: "PUT", json: { missed_inflorescences: Number(missed || 0), verified_count: verified === "" ? null : Number(verified), comment } });
              toast("Expert check saved"); reload(); } catch (x: any) { toast(x.message, true); }
          }}>
            <div className="form-grid">
              <label className="field"><span>Inflorescences the AI missed</span><input className="input" type="number" min={0} max={100} value={missed} onChange={(e) => setMissed(e.target.value)} /></label>
              <label className="field"><span>Verified total (if counted on site)</span><input className="input" type="number" min={0} max={100} value={verified} onChange={(e) => setVerified(e.target.value)} /></label>
            </div>
            <label className="field"><span>Comment</span><input className="input" value={comment} maxLength={2000} onChange={(e) => setComment(e.target.value)} /></label>
            <div><button className="btn primary">Save check</button></div>
          </form>
        </Card>
      )}
    </div>
  );
}
