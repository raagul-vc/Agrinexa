import { Link, useNavigate } from "react-router-dom";
import { BadgeCheck, Bug, Camera, Flower2, Grid3x3, Images, Info, Sprout, TrendingUp } from "lucide-react";
import { api, type Dashboard as D } from "../../api";
import { AreaChart, BarChart } from "../../charts";
import { useAuth, useEstate, useLoad } from "../../state";
import { AuthImg, Card, DataBadge, Empty, ErrorBox, Kpi, PageHead, Spinner, StatusBadge, fmt, fmtDate } from "../../ui";
import { WeatherCard } from "../../Weather";

export default function Dashboard() {
  const { estateId, estate } = useEstate();
  const { can } = useAuth();
  const nav = useNavigate();
  const { data, loading, error } = useLoad(() => api<D>(`/api/feature1/dashboard?weeks=12${estateId ? `&estate_id=${estateId}` : ""}`), [estateId]);
  const today = new Date().toISOString().slice(0, 10);
  if (error) return <ErrorBox msg={error} />;
  const k = data?.kpis;
  return (
    <div className="grid" style={{ gap: 20 }}>
      <PageHead eyebrow={<><Flower2 size={14} />Module 1 · Pollination Intelligence</>} title="Pollination dashboard"
        sub={<>Flowering activity across {estate ? estate.name : "your estates"}, from field captures and the field census. {data?.data_classes.map((c) => <DataBadge key={c} c={c} />)}</>}
        actions={<>
          {can("field", "admin") && <Link to="/pollination/capture" className="btn primary"><Camera size={16} />New capture</Link>}
          <Link to="/pollination/census" className="btn"><Sprout size={16} />Field census</Link>
        </>} />

      <div className="grid g-4">
        <Kpi icon={<Images size={19} />} label="Observations analysed" value={fmt(k?.observations)} hint={k ? `${fmt(k.in_progress)} in progress` : " "} />
        <Kpi icon={<Flower2 size={19} />} label="Inflorescences detected" value={fmt(k?.flowering_structures)}
          hint={k && k.observations ? `${fmt(k.flowering_structures / k.observations, 1)} per observation` : " "} />
        <Kpi tone="blue" icon={<Grid3x3 size={19} />} label="Palms / blocks covered" value={k ? `${fmt(k.palms_observed)} / ${fmt(k.blocks_covered)}` : "–"} hint="palms tagged on upload" />
        <Kpi tone="amber" icon={<BadgeCheck size={19} />} label="Awaiting expert review" value={fmt(k?.pending_reviews)} hint={k ? `${fmt(k.reviewed_detections)} reviewed` : " "} />
      </div>

      <div className="grid g-main">
        <Card title="Inflorescences detected per week" icon={<TrendingUp size={16} />} sub="last 12 weeks">
          {loading ? <Spinner /> : !data || !data.weekly.some((w) => w.observations) ? <Empty title="No observations yet">Upload a photo or video to start.</Empty> :
            <AreaChart label="Inflorescences detected per week" data={data.weekly.map((w) => ({
              label: new Date(w.week_start + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" }),
              value: w.flowering_structures, sub: `${w.observations} observation${w.observations === 1 ? "" : "s"}` }))} />}
        </Card>
        <WeatherCard estateId={estateId} end={today} />
      </div>

      <div className="grid g-main">
        <Card title="Inflorescences by block" icon={<Grid3x3 size={16} />} sub="total detected">
          {loading ? <Spinner /> : !data?.by_block.length ? <Empty title="No block data yet" /> :
            <BarChart label="Inflorescences detected by block" data={data.by_block.map((b) => ({
              label: b.block, value: b.flowering_structures, sub: `${b.observations} obs · ${fmt(b.mean_per_observation, 1)} per obs` }))} />}
        </Card>
        <Card title="Field census" icon={<Bug size={16} />} sub="measured in the field">
          {!data ? <Spinner /> : (
            <div className="grid" style={{ gap: 12 }}>
              <div className="grid g-2" style={{ gap: 10 }}>
                <div className="wx-stat"><span>Male / female tags</span><b className="num">{data.census.male_tags} / {data.census.female_tags}</b></div>
                <div className="wx-stat"><span>Census visits</span><b className="num">{data.census.visits}</b></div>
                <div className="wx-stat"><span>Weevils per spikelet</span><b className="num">{fmt(data.census.mean_weevils_per_spikelet, 1)}</b>
                  <span>{data.census.weevil_counts} anthesis counts</span></div>
                <div className="wx-stat"><span>Mean fruit set</span><b className="num">{data.census.mean_fruit_set_pct == null ? "–" : `${fmt(data.census.mean_fruit_set_pct, 1)}%`}</b>
                  <span>{data.census.bunch_analyses} bunch analyses</span></div>
              </div>
              <div className="notice"><Info size={16} /><span>Fruit-set <b>prediction</b> unlocks once enough tagged female inflorescences have both an anthesis visit and a bunch analysis. Until then only measured values are shown.</span></div>
            </div>
          )}
        </Card>
      </div>

      <Card title="Recent observations" icon={<Images size={16} />} right={<Link to="/pollination/observations" className="btn ghost sm">View all</Link>} pad={false}>
        {!data ? <Spinner /> : !data.recent.length ? <Empty title="Nothing captured yet" /> : (
          <div className="table-wrap"><table className="t"><thead><tr><th>Capture</th><th>Block / palm</th><th>Date</th><th>Inflorescences</th><th>Status</th></tr></thead>
            <tbody>{data.recent.map((o) => (
              <tr key={o.id} className="click" onClick={() => nav(`/pollination/observations/${o.id}`)}>
                <td><div className="cell-main"><AuthImg className="thumb" src={`/api/feature1/observations/${o.id}/thumb`} alt="" />
                  <div><b>#{o.id} · {o.media_kind === "video" ? "Video" : "Photo"}</b><span>{o.uploaded_by}</span></div></div></td>
                <td>{o.block}{o.palm ? ` · ${o.palm}` : ""}</td><td>{fmtDate(o.observed_on)}</td>
                <td className="num strong">{o.flower_count ?? "–"}</td><td><StatusBadge s={o.status} /></td>
              </tr>))}</tbody></table></div>
        )}
      </Card>
    </div>
  );
}
