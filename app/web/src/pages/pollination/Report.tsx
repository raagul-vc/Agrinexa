import { useState } from "react";
import { Download, FileText, Printer } from "lucide-react";
import { api, download, type Weather } from "../../api";
import { useAuth, useEstate, useLoad, useToast } from "../../state";
import { DataBadge, ErrorBox, Spinner, fmt, fmtDate } from "../../ui";

const PERIODS: [number | null, string][] = [[30, "Last 30 days"], [90, "Last 90 days"], [null, "All time"]];
const ST: Record<string, string> = { ok: "OK", watch: "Watch", risk: "Risk", not_assessed: "Not assessed", no_data: "No data" };

export default function Report() {
  const { estateId, estate } = useEstate(); const { user } = useAuth(); const toast = useToast();
  const [days, setDays] = useState<number | null>(30);
  const today = new Date().toISOString().slice(0, 10);
  const { data, error } = useLoad(async () => {
    if (!estateId) return null;
    const q = days ? `&days=${days}` : "";
    const [bs, cs, wx] = await Promise.all([
      api<any>(`/api/feature1/block-summary?estate_id=${estateId}${q}`), api<any>(`/api/feature1/conditions?estate_id=${estateId}`),
      api<Weather>(`/api/weather/estates/${estateId}?end=${today}&days=7`)]);
    return { bs, cs, wx };
  }, [estateId, days]);
  if (error) return <ErrorBox msg={error} />;
  if (!data) return <Spinner />;
  const { bs, cs, wx } = data;
  const blocks: any[] = bs.blocks; const cond: Record<number, any> = Object.fromEntries(cs.blocks.map((b: any) => [b.block_id, b]));
  const tot = blocks.reduce((a, r) => ({ c: a.c + r.observations, i: a.i + (r.inflorescences ?? 0), p: a.p + r.palms_observed,
    m: a.m + r.male_tags, f: a.f + r.female_tags }), { c: 0, i: 0, p: 0, m: 0, f: 0 });
  const fsVals = blocks.map((b) => b.fruit_set_pct).filter((v) => v != null);
  const dl = (path: string, name: string) => download(path, name).catch((e) => toast(e.message, true));
  return (
    <div className="grid report" style={{ gap: 18 }}>
      <div className="no-print page-head" style={{ marginBottom: 0 }}>
        <div><div className="eyebrow"><FileText size={14} />Pollination</div><h1>Estate report</h1></div>
        <div className="actions">
          <div className="seg">{PERIODS.map(([d, l]) => <button key={l} className={days === d ? "on" : ""} onClick={() => setDays(d)}>{l}</button>)}</div>
          <button className="btn" onClick={() => dl(`/api/feature1/reports/blocks.csv?estate_id=${estateId}${days ? `&days=${days}` : ""}`, `blocks_${today}.csv`)}><Download size={15} />Blocks (Excel)</button>
          <button className="btn" onClick={() => dl(`/api/feature1/reports/captures.csv?estate_id=${estateId}${days ? `&days=${days}` : ""}`, `captures_${today}.csv`)}><Download size={15} />Captures (Excel)</button>
          <button className="btn primary" onClick={() => window.print()}><Printer size={15} />Print / Save PDF</button>
        </div>
      </div>

      <section className="card card-pad report-sheet">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 16, flexWrap: "wrap", borderBottom: "2px solid var(--brand)", paddingBottom: 14 }}>
          <div><div className="eyebrow" style={{ marginBottom: 2 }}>AgriNexa · Pollination Intelligence</div>
            <h1 style={{ fontSize: 24 }}>Pollination report – {estate?.name} <DataBadge c={estate?.data_class ?? "real"} /></h1>
            <div className="muted small">{days ? `Last ${days} days` : "All time"} · generated {fmtDate(today)} by {user?.full_name || user?.username}</div></div>
          <div className="muted small" style={{ textAlign: "right" }}>{estate?.region}{estate?.country ? `, ${estate.country}` : ""}<br />{blocks.length} blocks</div>
        </div>

        <h3 className="rep-h">Summary</h3>
        <div className="grid g-4" style={{ gap: 10 }}>
          {[["Captures analysed", tot.c], ["Inflorescences detected", tot.i], ["Palms observed", tot.p], ["Tagged (male / female)", `${tot.m} / ${tot.f}`]].map(([k, v]) =>
            <div key={k as string} className="wx-stat"><span>{k}</span><b className="num">{v}</b></div>)}
        </div>
        <p className="small" style={{ margin: "10px 0 0" }}>
          Rain last 7 days: <b>{wx.available ? `${fmt(wx.rain_total_mm, 1)} mm (${wx.rainy_days_ge_1mm} rainy days, ${fmt(wx.temp_mean_c, 1)} °C, ${fmt(wx.rh_mean_pct)} % RH)` : "not available"}</b>.
          {" "}Measured fruit set: <b>{fsVals.length ? `${fmt(fsVals.reduce((a, b) => a + b, 0) / fsVals.length, 1)} % (mean of ${fsVals.length} block${fsVals.length > 1 ? "s" : ""})` : "no bunch analyses yet"}</b>.
        </p>

        <h3 className="rep-h">Blocks</h3>
        <div className="table-wrap"><table className="t">
          <thead><tr><th>Block</th><th>Captures</th><th>Inflorescences</th><th>Per capture</th><th>Male / female tags</th><th>Sex ratio (% F)</th><th>Fruit set</th><th>Condition</th><th>Last capture</th></tr></thead>
          <tbody>{blocks.map((b) => (
            <tr key={b.block_id}><td className="strong">{b.code}</td><td className="num">{b.observations}</td><td className="num">{b.inflorescences ?? "–"}</td>
              <td className="num">{fmt(b.per_observation, 1)}</td><td>{b.male_tags} / {b.female_tags}</td><td className="num">{b.sex_ratio_female_pct == null ? "–" : `${fmt(b.sex_ratio_female_pct, 1)} %`}</td>
              <td className="num">{b.fruit_set_pct == null ? "–" : `${fmt(b.fruit_set_pct, 1)} %`}</td>
              <td>{cond[b.block_id]?.data_available === 0 ? "No data" : ST[cond[b.block_id]?.overall] ?? "–"}</td><td>{fmtDate(b.last_observed)}</td></tr>))}</tbody>
        </table></div>
      </section>
    </div>
  );
}
