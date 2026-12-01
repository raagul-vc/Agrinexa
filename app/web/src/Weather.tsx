import { CloudRain, Droplets, Thermometer, Umbrella, CloudSun } from "lucide-react";
import { api, type Weather } from "./api";
import { BarChart } from "./charts";
import { Card, Spinner, fmt, fmtDate } from "./ui";
import { useLoad } from "./state";

export function WeatherCard({ estateId, end, title = "Weather – last 7 days" }: { estateId: number | null | undefined; end: string; title?: string }) {
  const { data: w, loading, error } = useLoad<Weather | null>(
    () => (estateId ? api<Weather>(`/api/weather/estates/${estateId}?end=${end}&days=7`) : Promise.resolve(null)), [estateId, end]);
  return (
    <Card title={title} icon={<CloudSun size={16} />} sub={w?.end ? `to ${fmtDate(w.end)}` : undefined}>
      {loading ? <Spinner label="Loading weather" /> : error ? <p className="muted small">Weather unavailable: {error}</p>
        : !w || !w.available ? <p className="muted small">{w?.reason ?? "Select an estate to see weather."}</p> : (
          <div className="grid" style={{ gap: 14 }}>
            <div className="wx-stats">
              <div className="wx-stat"><CloudRain size={15} /><b className="num">{fmt(w.rain_total_mm, 1)} mm</b><span>total rain</span></div>
              <div className="wx-stat"><Umbrella size={15} /><b className="num">{w.rainy_days_ge_1mm}/{w.days_with_data}</b><span>rainy days</span></div>
              <div className="wx-stat"><Thermometer size={15} /><b className="num">{fmt(w.temp_mean_c, 1)}°C</b><span>mean temp</span></div>
              <div className="wx-stat"><Droplets size={15} /><b className="num">{fmt(w.rh_mean_pct)}%</b><span>humidity</span></div>
            </div>
            <BarChart label="Daily rain (mm)" height={150} color="var(--series-rain)" unit=" mm"
              data={(w.daily ?? []).map((d) => ({ label: new Date(d.day + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" }),
                value: d.rain_mm ?? 0, sub: `${fmt(d.temp_mean_c, 1)}°C · ${fmt(d.rh_mean_pct)}% RH${d.source.includes("forecast") ? " · model data" : ""}` }))} />
            <p className="muted small" style={{ margin: 0 }}>Gridded weather (reanalysis/model) for the estate location – not a rain gauge. Data: Open-Meteo.com (CC BY 4.0).</p>
          </div>
        )}
    </Card>
  );
}
