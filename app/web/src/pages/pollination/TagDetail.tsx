import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Bug, Plus, Scale } from "lucide-react";
import { api, type Tag } from "../../api";
import { useAuth, useLoad, useToast } from "../../state";
import { Card, Empty, ErrorBox, Modal, PageHead, Ring, Spinner, StatusBadge, fmtDate, human } from "../../ui";
import { WeatherCard } from "../../Weather";

const STAGES = ["pre_anthesis", "anthesis", "post_anthesis", "developing_bunch", "ripe_bunch", "rotten_or_aborted"];
const today = () => new Date().toISOString().slice(0, 10);

export default function TagDetail() {
  const { id } = useParams(); const { can } = useAuth(); const toast = useToast();
  const { data: t, error, reload } = useLoad(() => api<Tag>(`/api/feature1/census/tags/${id}`), [id]);
  const [visit, setVisit] = useState(false); const [bunch, setBunch] = useState(false);
  const [v, setV] = useState({ date: today(), stage: "anthesis", sp: "", wv: "", obs: "", notes: "" });
  const [b, setB] = useState({ date: today(), w: "", fe: "", pa: "", ab: "0", mn: "" });
  if (error) return <ErrorBox msg={error} />;
  if (!t) return <Spinner />;
  const write = can("field", "agronomist", "admin");
  const visits = t.visit_list ?? [];
  const last = visits.length ? visits[visits.length - 1].visit_date : t.first_seen;
  const send = async (path: string, method: string, json: unknown, ok: string, close: () => void) => {
    try { await api(path, { method, json }); toast(ok); close(); reload(); } catch (x: any) { toast(x.message, true); }
  };
  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead eyebrow={<Link to="/pollination/census" style={{ display: "inline-flex", gap: 6, alignItems: "center" }}><ArrowLeft size={14} />Field census</Link>}
        title={<span style={{ display: "inline-flex", gap: 10, alignItems: "center" }}>Tag {t.tag_code} <span className={`badge ${t.sex === "female" ? "brand" : t.sex === "male" ? "info" : "outline"}`} style={{ textTransform: "capitalize" }}>{t.sex}</span><StatusBadge s={t.status} /></span>}
        sub={<>Palm {t.palm} · first seen {fmtDate(t.first_seen)}{t.notes ? ` · ${t.notes}` : ""}</>}
        actions={write && <>
          <button className="btn primary" onClick={() => setVisit(true)}><Plus size={16} />Add visit</button>
          {t.sex === "female" && <button className="btn" onClick={() => { if (t.bunch) setB({ date: t.bunch.harvest_date, w: String(t.bunch.bunch_weight_kg ?? ""), fe: String(t.bunch.fertile_fruits), pa: String(t.bunch.parthenocarpic_fruits), ab: String(t.bunch.aborted_fruits), mn: t.bunch.method_notes }); setBunch(true); }}>
            <Scale size={16} />{t.bunch ? "Edit" : "Record"} bunch analysis</button>}
        </>} />
      <div className="grid g-side">
        <Card title="Visit history" icon={<Bug size={16} />} sub={`${visits.length} visit${visits.length === 1 ? "" : "s"}`}>
          {!visits.length ? <Empty title="No visits yet">Record the stage at each visit; on male inflorescences at anthesis, add a weevil count.</Empty> : (
            <div className="timeline">{[...visits].reverse().map((x) => (
              <div key={x.id} className={`tl-item ${x.stage === "anthesis" ? "anthesis" : ""}`}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                  <b style={{ textTransform: "capitalize" }}>{human(x.stage)}</b><span className="when">{fmtDate(x.visit_date)} · {x.recorded_by}</span></div>
                {x.weevils_per_spikelet != null && <div className="small"><b className="num">{x.weevils_per_spikelet}</b> weevils per spikelet <span className="muted">({x.weevils_counted} on {x.spikelets_sampled} spikelets)</span></div>}
                {x.notes && <div className="small muted">{x.notes}</div>}
                {x.observation_id && <Link className="small" to={`/pollination/observations/${x.observation_id}`}>Linked capture #{x.observation_id}</Link>}
              </div>))}</div>
          )}
        </Card>
        <div className="grid" style={{ gap: 18, alignContent: "start" }}>
          <Card title="Bunch analysis" icon={<Scale size={16} />}>
            {t.sex !== "female" ? <p className="muted" style={{ margin: 0 }}>Bunch analysis applies to female inflorescences only.</p>
              : !t.bunch ? <Empty title="Not harvested yet">Record fertile, parthenocarpic and aborted fruits after harvest.</Empty> : (
                <div style={{ display: "flex", gap: 18, alignItems: "center", flexWrap: "wrap" }}>
                  {t.bunch.fruit_set_pct != null && <Ring value={t.bunch.fruit_set_pct} label="fruit set" />}
                  <dl className="kv"><dt>Harvested</dt><dd>{fmtDate(t.bunch.harvest_date)}</dd>
                    <dt>Bunch weight</dt><dd>{t.bunch.bunch_weight_kg ? `${t.bunch.bunch_weight_kg} kg` : "–"}</dd>
                    <dt>Fertile</dt><dd className="num">{t.bunch.fertile_fruits}</dd><dt>Parthenocarpic</dt><dd className="num">{t.bunch.parthenocarpic_fruits}</dd>
                    <dt>Aborted</dt><dd className="num">{t.bunch.aborted_fruits}</dd><dt>By</dt><dd>{t.bunch.analysed_by}</dd></dl>
                </div>)}
          </Card>
          <WeatherCard estateId={t.estate_id} end={last} title="Weather before latest visit" />
          {write && <Card title="Status"><div className="seg" style={{ flexWrap: "wrap" }}>{["active", "harvested", "aborted", "lost"].map((s) =>
            <button key={s} className={t.status === s ? "on" : ""} style={{ textTransform: "capitalize" }} onClick={() => send(`/api/feature1/census/tags/${t.id}`, "PATCH", { status: s }, "Status updated", () => {})}>{s}</button>)}</div></Card>}
        </div>
      </div>

      {visit && <Modal title="Add visit" onClose={() => setVisit(false)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); send(`/api/feature1/census/tags/${t.id}/visits`, "POST", {
          visit_date: v.date, stage: v.stage, spikelets_sampled: v.sp ? Number(v.sp) : null, weevils_counted: v.wv ? Number(v.wv) : null,
          observation_id: v.obs ? Number(v.obs) : null, notes: v.notes }, "Visit saved", () => setVisit(false)); }}>
          <div className="form-grid">
            <label className="field"><span>Date</span><input className="input" type="date" min={t.first_seen} max={today()} value={v.date} onChange={(e) => setV({ ...v, date: e.target.value })} required /></label>
            <label className="field"><span>Stage</span><select className="select" value={v.stage} onChange={(e) => setV({ ...v, stage: e.target.value })}>
              {STAGES.map((s) => <option key={s} value={s}>{human(s)}</option>)}</select></label>
            {t.sex === "male" && <>
              <label className="field"><span>Spikelets sampled</span><input className="input" type="number" min={1} max={500} value={v.sp} onChange={(e) => setV({ ...v, sp: e.target.value })} /></label>
              <label className="field"><span>Weevils counted</span><input className="input" type="number" min={0} value={v.wv} onChange={(e) => setV({ ...v, wv: e.target.value })} /></label></>}
            <label className="field"><span>Linked capture # (optional)</span><input className="input" type="number" min={1} value={v.obs} onChange={(e) => setV({ ...v, obs: e.target.value })} /></label>
          </div>
          <label className="field"><span>Notes</span><input className="input" maxLength={2000} value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></label>
          <div className="actions"><button className="btn primary">Save visit</button><button type="button" className="btn ghost" onClick={() => setVisit(false)}>Cancel</button></div>
        </form></Modal>}

      {bunch && <Modal title="Bunch analysis" onClose={() => setBunch(false)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={(e) => { e.preventDefault(); send(`/api/feature1/census/tags/${t.id}/bunch`, "PUT", {
          harvest_date: b.date, bunch_weight_kg: b.w ? Number(b.w) : null, fertile_fruits: Number(b.fe), parthenocarpic_fruits: Number(b.pa),
          aborted_fruits: Number(b.ab || 0), method_notes: b.mn }, "Bunch analysis saved", () => setBunch(false)); }}>
          <div className="form-grid">
            <label className="field"><span>Harvest date</span><input className="input" type="date" min={t.first_seen} max={today()} value={b.date} onChange={(e) => setB({ ...b, date: e.target.value })} required /></label>
            <label className="field"><span>Bunch weight (kg)</span><input className="input" type="number" step="0.1" min={0.1} max={100} value={b.w} onChange={(e) => setB({ ...b, w: e.target.value })} /></label>
            <label className="field"><span>Fertile fruits</span><input className="input" type="number" min={0} required value={b.fe} onChange={(e) => setB({ ...b, fe: e.target.value })} /></label>
            <label className="field"><span>Parthenocarpic fruits</span><input className="input" type="number" min={0} required value={b.pa} onChange={(e) => setB({ ...b, pa: e.target.value })} /></label>
            <label className="field"><span>Aborted fruits</span><input className="input" type="number" min={0} value={b.ab} onChange={(e) => setB({ ...b, ab: e.target.value })} /></label>
          </div>
          <label className="field"><span>Method notes</span><input className="input" maxLength={2000} value={b.mn} onChange={(e) => setB({ ...b, mn: e.target.value })} /></label>
          <p className="muted small" style={{ margin: 0 }}>Fruit set = fertile ÷ (fertile + parthenocarpic + aborted). Raw counts are stored, so the definition can be changed later.</p>
          <div className="actions"><button className="btn primary">Save analysis</button><button type="button" className="btn ghost" onClick={() => setBunch(false)}>Cancel</button></div>
        </form></Modal>}
    </div>
  );
}
