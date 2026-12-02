import { useEffect, useState } from "react";
import { CloudRain, Gauge, Settings2 } from "lucide-react";
import { api } from "../../api";
import { useAuth, useEstate, useLoad, useToast } from "../../state";
import { Card, DataBadge, Empty, ErrorBox, Modal, PageHead, Spinner, fmt, fmtDate } from "../../ui";

type F = { value: number | null; n: number; status: string; estate_median: number | null; vs_median_pct: number | null };
type Row = { block_id: number; code: string; overall: string; data_available: number; factors: Record<string, F> };
type Resp = {
  estate: { name: string; data_class: string }; window: { start: string; end: string; days: number; fruit_set_days: number };
  rain_7d: { value: number | null; rainy_days: number | null; status: string; available: boolean; reason: string | null };
  thresholds: Record<string, any>; thresholds_meta: { set: boolean; updated_at: string | null }; evidence: Record<string, string>;
  blocks: Row[]; wording: string;
};
const ST: Record<string, [string, string]> = {
  ok: ["good", "OK"], watch: ["warn", "Watch"], risk: ["bad", "Risk"], not_assessed: ["outline", "Not assessed"], no_data: ["", "No data"], context: ["info", "Context"],
};
const Badge = ({ s }: { s: string }) => <span className={`badge ${ST[s]?.[0] ?? ""}`}>{ST[s]?.[1] ?? s}</span>;
const FACTORS: [string, string, number, string][] = [
  ["weevils_per_spikelet", "Weevils / male spikelet", 1, ""], ["male_at_anthesis", "Male at anthesis", 0, ""],
  ["fruit_set_pct", "Fruit set (measured)", 1, "%"], ["inflorescences_per_capture", "Inflorescences / capture", 1, ""],
];

function Cell({ f, d, unit }: { f: F; d: number; unit: string }) {
  if (f.value == null) return <span className="muted">–</span>;
  return (
    <div style={{ display: "grid", gap: 3 }}>
      <span className="num strong">{fmt(f.value, f.value % 1 ? d : 0)}{unit} <span className="muted small" style={{ fontWeight: 400 }}>n={f.n}</span></span>
      <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
        {f.status !== "context" && <Badge s={f.status} />}
        {f.vs_median_pct != null && <span className="small muted">{f.vs_median_pct > 0 ? "+" : ""}{f.vs_median_pct}% vs estate</span>}
      </span>
    </div>
  );
}

export default function Conditions() {
  const { estateId, estate } = useEstate(); const { can } = useAuth(); const toast = useToast();
  const { data, error, loading, reload } = useLoad(() => (estateId ? api<Resp>(`/api/feature1/conditions?estate_id=${estateId}`) : Promise.resolve(null)), [estateId]);
  const [edit, setEdit] = useState(false); const [t, setT] = useState<Record<string, any>>({});
  useEffect(() => { if (data) setT(data.thresholds); }, [data]);
  if (error) return <ErrorBox msg={error} />;
  const field = (k: string, label: string, step = "1") => (
    <label className="field"><span>{label}</span><input className="input" type="number" step={step} min={0} value={t[k] ?? ""}
      onChange={(e) => setT({ ...t, [k]: e.target.value === "" ? null : Number(e.target.value) })} /></label>);
  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead eyebrow={<><Gauge size={14} />Pollination</>} title="Pollination conditions"
        sub={<>{estate?.name ?? "Estate"} <DataBadge c={estate?.data_class ?? "real"} /></>}
        actions={can("agronomist", "admin") && <button className="btn" onClick={() => setEdit(true)}><Settings2 size={16} />Thresholds</button>} />
      {!data || loading ? <Spinner /> : (<>
        <div className="grid g-3">
          <Card title="Rain, last 7 days" icon={<CloudRain size={16} />}>
            {data.rain_7d.available ? <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <div style={{ fontSize: 28, fontWeight: 700 }} className="num">{fmt(data.rain_7d.value, 1)} mm</div><Badge s={data.rain_7d.status} />
              <span className="muted small">{data.rain_7d.rainy_days} rainy days</span></div>
              : <p className="muted small" style={{ margin: 0 }}>{data.rain_7d.reason}</p>}
          </Card>
          <Card title="Period">
            <div className="small">Census & captures: <b>{fmtDate(data.window.start)} – {fmtDate(data.window.end)}</b> ({data.window.days} days)</div>
            <div className="small muted">Fruit set: last {data.window.fruit_set_days} days</div>
          </Card>
          <Card title="Thresholds">
            {data.thresholds_meta.set ? <div className="small">Updated {fmtDate(data.thresholds_meta.updated_at)}
              {data.thresholds.source_note && <div className="muted">Source: {data.thresholds.source_note}</div>}</div>
              : <div className="small muted">Not set yet</div>}
          </Card>
        </div>
        <Card title="Blocks" sub={`${data.blocks.length}`} pad={false}>
          {!data.blocks.length ? <Empty title="No blocks" /> : (
            <div className="table-wrap"><table className="t">
              <thead><tr><th>Block</th><th>Overall</th>{FACTORS.map(([, l]) => <th key={l}>{l}</th>)}</tr></thead>
              <tbody>{data.blocks.map((r) => (
                <tr key={r.block_id}><td className="strong">{r.code}</td>
                  <td>{r.data_available === 0 ? <span className="muted small">no census data</span> : <Badge s={r.overall} />}</td>
                  {FACTORS.map(([k, , d, u]) => <td key={k}><Cell f={r.factors[k]} d={d} unit={u} /></td>)}</tr>))}</tbody></table></div>
          )}
        </Card>
      </>)}
      {edit && data && <Modal title="Pollination thresholds" onClose={() => setEdit(false)}>
        <form className="grid" style={{ gap: 14 }} onSubmit={async (e) => {
          e.preventDefault();
          try { await api("/api/feature1/conditions/thresholds", { method: "PUT", json: t }); toast("Thresholds saved"); setEdit(false); reload(); }
          catch (x: any) { toast(x.message, true); }
        }}>
          <p className="muted small" style={{ margin: 0 }}>Leave empty for no status.</p>
          <div className="form-grid">{field("weevils_watch", "Weevils/spikelet – watch below", "0.1")}{field("weevils_risk", "Weevils/spikelet – risk below", "0.1")}
            {field("male_watch", "Male at anthesis – watch below")}{field("male_risk", "Male at anthesis – risk below")}
            {field("fruit_set_watch", "Fruit set % – watch below", "0.1")}{field("fruit_set_risk", "Fruit set % – risk below", "0.1")}
            {field("rain_watch_mm", "Rain 7 days mm – watch above", "0.1")}{field("rain_risk_mm", "Rain 7 days mm – risk above", "0.1")}
            {field("window_days", "Census period (days)")}{field("fruit_set_days", "Fruit-set period (days)")}</div>
          <label className="field"><span>Source of these values</span><input className="input" maxLength={1000} value={t.source_note ?? ""} onChange={(e) => setT({ ...t, source_note: e.target.value })}
            placeholder="e.g. estate agronomist, MPOB advisory 2026" /></label>
          <div className="actions"><button className="btn primary">Save thresholds</button><button type="button" className="btn ghost" onClick={() => setEdit(false)}>Cancel</button></div>
        </form></Modal>}
    </div>
  );
}
