"""Weather context from Open-Meteo, cached per estate and day.

* Days older than ARCHIVE_LAG_DAYS: historical archive (ERA5-based reanalysis).
* More recent days: forecast API (model analysis). These rows are re-fetched from the archive later.
Values describe a ~10-25 km grid cell at the estate coordinates; they are NOT rain-gauge measurements.
"""
import logging
from datetime import date, timedelta

import httpx
from sqlalchemy import select

from .models import WeatherDaily

log = logging.getLogger("agrinexa.weather")
DAILY = "precipitation_sum,temperature_2m_mean,temperature_2m_max,relative_humidity_2m_mean"
ARCHIVE_LAG_DAYS = 6
NOTE = ("Gridded weather from Open-Meteo (reanalysis / model) for the estate coordinates - not a rain gauge. "
        "Weather data by Open-Meteo.com, CC BY 4.0.")


def http_fetch(lat, lon, start: date, end: date, archive: bool, api_key: str = ""):
    if archive:
        url = "https://customer-archive-api.open-meteo.com/v1/archive" if api_key else "https://archive-api.open-meteo.com/v1/archive"
    else:
        url = "https://customer-api.open-meteo.com/v1/forecast" if api_key else "https://api.open-meteo.com/v1/forecast"
    params = {"latitude": lat, "longitude": lon, "start_date": start.isoformat(), "end_date": end.isoformat(),
              "daily": DAILY, "timezone": "auto"}
    if api_key:
        params["apikey"] = api_key
    r = httpx.get(url, params=params, timeout=20)
    r.raise_for_status()
    d = r.json()["daily"]
    return [{"day": date.fromisoformat(t), "precipitation_mm": d["precipitation_sum"][i], "temp_mean_c": d["temperature_2m_mean"][i],
             "temp_max_c": d["temperature_2m_max"][i], "rh_mean_pct": d["relative_humidity_2m_mean"][i]} for i, t in enumerate(d["time"])]


def get_window(db, estate, end: date, days: int, settings, fetch=http_fetch, today: date | None = None):
    """Return dict with available flag, rows and totals for [end-days+1, end]."""
    today = today or date.today()
    if not settings.weather_enabled:
        return {"available": False, "reason": "weather context is switched off (AGRINEXA_WEATHER=0)"}
    if estate.latitude is None or estate.longitude is None:
        return {"available": False, "reason": "this estate has no coordinates - an admin can add latitude/longitude"}
    end = min(end, today); start = end - timedelta(days=days - 1)
    cached = {w.day: w for w in db.scalars(select(WeatherDaily).where(WeatherDaily.estate_id == estate.id,
                                                                     WeatherDaily.day >= start, WeatherDaily.day <= end))}
    cutoff = today - timedelta(days=ARCHIVE_LAG_DAYS)
    need = [start + timedelta(days=i) for i in range(days)]
    need = [d for d in need if d not in cached or (cached[d].source == "open-meteo-forecast" and d <= cutoff)]
    try:
        for archive, ds in ((True, [d for d in need if d <= cutoff]), (False, [d for d in need if d > cutoff])):
            if not ds:
                continue
            for row in fetch(estate.latitude, estate.longitude, min(ds), max(ds), archive, settings.openmeteo_api_key):
                if row["day"] not in ds or all(row[k] is None for k in ("precipitation_mm", "temp_mean_c", "rh_mean_pct")):
                    continue  # do not cache empty values (archive not yet published for that day)
                w = cached.get(row["day"]) or WeatherDaily(estate_id=estate.id, day=row["day"], source="")
                for k in ("precipitation_mm", "temp_mean_c", "temp_max_c", "rh_mean_pct"):
                    setattr(w, k, row[k])
                w.source = "open-meteo-archive" if archive else "open-meteo-forecast"
                db.add(w); cached[row["day"]] = w
        db.commit()
    except (httpx.HTTPError, KeyError, ValueError) as e:
        db.rollback()
        log.warning("weather fetch failed for estate %s: %s", estate.id, e)
        if not cached:
            return {"available": False, "reason": "weather service could not be reached - try again later"}
    rows = [cached[d] for d in sorted(cached) if start <= d <= end]
    rain = [w.precipitation_mm for w in rows if w.precipitation_mm is not None]
    temp = [w.temp_mean_c for w in rows if w.temp_mean_c is not None]
    rh = [w.rh_mean_pct for w in rows if w.rh_mean_pct is not None]
    return {"available": bool(rows), "reason": None if rows else "no weather data for these dates",
            "start": start.isoformat(), "end": end.isoformat(), "days_requested": days, "days_with_data": len(rows),
            "rain_total_mm": round(sum(rain), 1) if rain else None, "rainy_days_ge_1mm": sum(1 for r in rain if r >= 1),
            "temp_mean_c": round(sum(temp) / len(temp), 1) if temp else None, "rh_mean_pct": round(sum(rh) / len(rh)) if rh else None,
            "daily": [{"day": w.day.isoformat(), "rain_mm": w.precipitation_mm, "temp_mean_c": w.temp_mean_c, "temp_max_c": w.temp_max_c,
                       "rh_mean_pct": w.rh_mean_pct, "source": w.source} for w in rows],
            "note": NOTE}
