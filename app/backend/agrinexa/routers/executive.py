"""Executive Estate Dossier: one read-only summary of an estate across Modules 1-5.

Every number is taken from the same service functions the module screens use (detector output, census records,
the active Ridge models, saved scenarios, verified inspections, registered edge nodes). Nothing is estimated here;
a missing value stays null and is explained in `notes`.
"""
from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select

from .. import feature2_service as f2
from .. import feature3_service as f3
from .. import feature4_service as f4
from .. import feature5_service as f5
from ..deps import current_user, get_db
from ..models import Estate, ModelVersion, Observation
from ..models_f5 import EdgeNode, FederatedSyncRound
from . import feature1

router = APIRouter(prefix="/api/report")

M1_METRICS = ("source", "box_ap50", "box_f1", "image_presence_f1", "tree_count_mae", "tree_count_within_1")
M2_METRICS = ("source", "test_mae", "test_rmse", "test_r2", "val_mae")


def _pick(d: dict | None, keys) -> dict:
    return {k: d[k] for k in keys if d and d.get(k) is not None}


@router.get("/executive")
def executive(request: Request, estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    est = db.get(Estate, estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    settings = request.app.state.settings
    notes: list[str] = []
    card = f5._estate_card(db, est, settings)

    # ---- Module 1: detector captures + field census (measured / detected values only)
    dash = feature1.dashboard(estate_id=estate_id, weeks=12, user=user, db=db)
    by_class = dict(db.execute(select(Observation.data_class, func.count(Observation.id))
                               .where(Observation.estate_id == estate_id, Observation.status == "done")
                               .group_by(Observation.data_class)).all())
    f1_mv = db.scalar(select(ModelVersion).where(ModelVersion.feature == "feature1", ModelVersion.lifecycle == "active")
                      .order_by(ModelVersion.id.desc()))
    if by_class.get("demo"):
        notes.append(f"{by_class['demo']} Module 1 capture(s) are sample D1 media analysed by the evaluated detector "
                     f"(data class 'demo'); they are not field captures of {est.name} and are never used for retraining.")
    m1 = {"kpis": dash["kpis"], "census": dash["census"], "captures_by_data_class": by_class,
          "by_block": dash["by_block"],
          "model": {"name": f1_mv.name, "metrics": _pick(f1_mv.metrics, M1_METRICS)} if f1_mv else None}

    # ---- Module 2: yield baseline, age-peer benchmark, DRIS
    m2: dict = {"mode": card["yield_mode"], "unit": card["m2"]["unit"], "median_yield": card["m2"]["median_yield"],
                "median_period": card["m2"]["median_period"], "years": card["m2"]["years"],
                "leaf_labs": card["m2"]["leaf_labs"], "soil_labs": card["m2"]["soil_labs"], "treatments": card["m2"]["treatments"],
                "treatment_focus": card["m2"]["treatment_focus"], "error": None}
    try:
        a = f2.compute_estate_analytics(db, estate_id, settings)
        rows = a["blocks"]
        below = sorted((r for r in rows if r.get("vs_peer_pct") is not None and r["vs_peer_pct"] < -10),
                       key=lambda r: r["vs_peer_pct"])
        fc = [r for r in rows if r.get("forecast_next_t_ha") is not None]
        lim = Counter(r["leaf"]["most_limiting"] for r in rows if r.get("leaf") and r["leaf"].get("most_limiting"))
        low = Counter(r["leaf"]["most_limiting"] for r in rows if r.get("leaf") and r["leaf"].get("most_limiting")
                      and r["leaf"].get("statuses", {}).get(r["leaf"]["most_limiting"]) == "low")
        m2.update({
            "yield_unit": a["yield_unit"], "kpis": a["kpis"], "forecast_interval": a["forecast_interval"],
            "model": {"name": a["model"]["name"], "metrics": _pick(a["model"]["metrics"], M2_METRICS)} if a.get("model") else None,
            "forecast": {"blocks": len(fc), "target": fc[0].get("forecast_target") if fc else None,
                         "mean_t_ha": round(sum(r["forecast_next_t_ha"] for r in fc) / len(fc), 3) if fc else None},
            "below_peer": [{"block_id": r["block_id"], "code": r["code"], "vs_peer_pct": r["vs_peer_pct"], "avg_12m_t_ha": r.get("avg_12m_t_ha")}
                           for r in below[:5]],
            "below_peer_total": len(below),
            "limiting_nutrients": [{"nutrient": k, "blocks": v, "low": low.get(k, 0)} for k, v in lim.most_common()],
        })
    except Exception as e:  # noqa: BLE001 - shown to the reader instead of failing the whole dossier
        m2["error"] = str(e)

    # ---- Module 3: saved counterfactual scenarios
    scen = f3.list_scenarios(db, estate_id)
    m3 = {"saved": len(scen), "recent": [{
        "id": s["id"], "name": s["name"], "created_at": s["created_at"], "scope": s["summary"].get("scope"),
        "block": s["summary"].get("block_code"), "unit": s["summary"].get("unit"), "periods": s["summary"].get("periods"),
        "baseline_t_ha": s["summary"].get("baseline_t_ha"), "harvest_adjusted_t_ha": s["summary"].get("harvest_adjusted_t_ha"),
        "delta_t_ha": s["summary"].get("delta_t_ha"), "delta_ffb_t": s["summary"].get("delta_ffb_t"),
        "model_name": s["summary"].get("model_name")} for s in scen[:5]]}

    # ---- Module 4: inspection queue, tasks, verified hit rate
    m4: dict = {**card["m4"], "error": None}
    try:
        pr = f4.compute_priorities(db, estate_id, settings)
        m4.update({"bands": pr["bands"], "top": [{"block_id": b["block_id"], "code": b["code"], "band": b["band"], "score": b["score"],
                                                 "reasons": [r["label"] for r in b["reasons"] if not r.get("suppressed")]}
                                                for b in pr["blocks"] if b["score"] > 0][:5]})
    except Exception as e:  # noqa: BLE001
        m4["error"] = str(e)
    m4["hit_rate_detail"] = f4.hit_rates(db, estate_id)

    # ---- Module 5: network & edge (hidden while the module is switched off)
    if not settings.enable_module_5:
        return {"estate": {"id": est.id, "name": est.name, "region": est.region, "country": est.country,
                           "data_class": est.data_class, "blocks": len(est.blocks)},
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "generated_by": user.full_name or user.username,
                "open_modules": [m for m in card["open_modules"] if m != "m5"] if isinstance(card.get("open_modules"), list) else card["open_modules"],
                "m1": m1, "m2": m2, "m3": m3, "m4": m4, "m5": None, "notes": notes}
    nodes = db.scalars(select(EdgeNode).where(EdgeNode.estate_id == estate_id).order_by(EdgeNode.node_code)).all()
    rounds = [r for r in db.scalars(select(FederatedSyncRound).order_by(FederatedSyncRound.id.desc())) if estate_id in (r.estate_ids or [])]
    status = Counter(f5.effective_status(n) for n in nodes)
    m5 = {"pooling": card["pooling"], "edge_nodes": len(nodes), "node_status": dict(status),
          "nodes_with_model": sum(1 for n in nodes if n.assigned_model_sha256),
          "fed_rounds": len(rounds), "last_round": f5.round_out(rounds[0]) if rounds else None,
          "network_real_estates": db.scalar(select(func.count(Estate.id)).where(Estate.data_class == "real")) or 0}
    if not nodes:
        notes.append("No edge node has been registered for this estate, so no device telemetry is shown.")

    return {"estate": {"id": est.id, "name": est.name, "region": est.region, "country": est.country, "data_class": est.data_class,
                       "blocks": len(est.blocks)},
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "generated_by": user.full_name or user.username,
            "open_modules": card["open_modules"],
            "m1": m1, "m2": m2, "m3": m3, "m4": m4, "m5": m5, "notes": notes}
