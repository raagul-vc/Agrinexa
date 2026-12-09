import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Camera, Images, Search, Video, ImageIcon } from "lucide-react";
import { SOURCE_LABEL, api, type Observation } from "../../api";
import { useAuth, useEstate, useLoad } from "../../state";
import { AuthImg, Card, DataBadge, Empty, ErrorBox, PageHead, Spinner, StatusBadge, fmtDate } from "../../ui";

export default function Observations() {
  const { estate, estateId } = useEstate(); const { can } = useAuth(); const nav = useNavigate();
  const [params] = useSearchParams();
  const [block, setBlock] = useState<number | "">(() => Number(params.get("block")) || ""); const [status, setStatus] = useState(""); const [palm, setPalm] = useState("");
  const qs = new URLSearchParams({ limit: "300" });
  if (estateId) qs.set("estate_id", String(estateId)); if (block) qs.set("block_id", String(block));
  if (status) qs.set("status", status); if (palm.trim()) qs.set("palm", palm.trim());
  const { data, loading, error } = useLoad(() => api<Observation[]>(`/api/feature1/observations?${qs}`), [qs.toString()]);
  return (
    <div className="grid" style={{ gap: 18 }}>
      <PageHead eyebrow={<><Images size={14} />Pollination</>} title="Observations"
        actions={can("worker", "admin") && <Link to="/pollination/capture" className="btn primary"><Camera size={16} />New capture</Link>} />
      <div className="toolbar">
        <div className="search"><Search size={16} /><input className="input" placeholder="Search palm tag" value={palm} onChange={(e) => setPalm(e.target.value)} aria-label="Search palm tag" /></div>
        <select className="select" style={{ width: 170 }} value={block} onChange={(e) => setBlock(e.target.value ? Number(e.target.value) : "")} aria-label="Block">
          <option value="">All blocks</option>{estate?.blocks.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}
        </select>
        <div className="seg" role="group" aria-label="Status">
          {[["", "All"], ["done", "Analysed"], ["processing", "Analysing"], ["failed", "Failed"]].map(([v, l]) =>
            <button key={v} className={status === v ? "on" : ""} onClick={() => setStatus(v)}>{l}</button>)}
        </div>
      </div>
      {error ? <ErrorBox msg={error} /> : (
        <Card pad={false}>
          {loading && !data ? <Spinner /> : !data?.length ? <Empty title="No observations match" icon={<Images size={22} />}>Try another filter, or upload a new capture.</Empty> : (
            <div className="table-wrap"><table className="t">
              <thead><tr><th>Capture</th><th>Block</th><th>Palm</th><th>Date</th><th>Inflorescences</th><th>Female / male</th><th>Source</th><th>Status</th><th>Reviewed</th></tr></thead>
              <tbody>{data.map((o) => (
                <tr key={o.id} className="click" onClick={() => nav(`/pollination/observations/${o.id}`)}>
                  <td><div className="cell-main">
                    <AuthImg className="thumb" src={`/api/feature1/observations/${o.id}/thumb`} alt="" fallback={<div className="thumb" style={{ display: "grid", placeItems: "center" }}>{o.media_kind === "video" ? <Video size={16} className="muted" /> : <ImageIcon size={16} className="muted" />}</div>} />
                    <div><b>#{o.id} · {o.media_kind === "video" ? "Video" : "Photo"}</b><span>by {o.uploaded_by}</span></div></div></td>
                  <td>{o.block} <DataBadge c={o.data_class} /></td><td>{o.palm ?? <span className="muted">–</span>}</td><td>{fmtDate(o.observed_on)}</td>
                  <td className="num strong" style={{ fontSize: 15 }}>{o.flower_count ?? "–"}</td>
                  <td className="small">{o.female_count != null ? `${o.female_count} F · ${(o.male_count ?? 0) + (o.male_dead_count ?? 0)} M` : <span className="muted">–</span>}</td>
                  <td><span className="badge outline">{SOURCE_LABEL[o.source ?? "upload"] ?? o.source}</span></td><td><StatusBadge s={o.status} /></td>
                  <td>{o.status !== "done" || !o.detections_total ? <span className="muted">–</span>
                    : o.detections_reviewed === o.detections_total ? <span className="badge good"><span className="dot" />{o.detections_reviewed}/{o.detections_total}</span>
                    : <span className="badge outline">{o.detections_reviewed}/{o.detections_total}</span>}</td>
                </tr>))}</tbody></table></div>
          )}
        </Card>
      )}
    </div>
  );
}
