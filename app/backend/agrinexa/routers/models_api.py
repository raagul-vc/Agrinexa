"""Model registry and self-learning loop API (Feature 1).

GET  /api/feature1/models                 all model versions with their measured metrics
GET  /api/feature1/retrain/readiness      how much expert-verified data is usable for retraining (admin)
POST /api/feature1/retrain                start a retraining job -> produces a CANDIDATE (admin)
GET  /api/feature1/retrain/jobs           job history with live stage (admin)
POST /api/feature1/models/{id}/activate   human approval: switch the live model (admin); also used for rollback
"""
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import retrain
from ..deps import audit, current_user, get_db, require_roles
from ..models import ModelVersion, TrainingJob

router = APIRouter(prefix="/api/feature1")


def mv_out(m: ModelVersion, live_id=None):
    return {"id": m.id, "name": m.name, "lifecycle": m.lifecycle, "status": m.status, "live": m.id == live_id,
            "metrics": m.metrics, "settings": m.settings, "notes": m.notes, "created_at": m.created_at.isoformat(),
            "activated_at": m.activated_at.isoformat() if m.activated_at else None, "has_files": bool(m.run_dir and Path(m.run_dir, "best.pt").exists())}


@router.get("/models")
def list_models(request: Request, user=Depends(current_user), db=Depends(get_db)):
    w = request.app.state.worker
    return [mv_out(m, w.mv if w else None) for m in db.scalars(select(ModelVersion).where(ModelVersion.feature == "feature1").order_by(ModelVersion.id.desc()))]


@router.get("/retrain/readiness")
def readiness(request: Request, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    _, summary = retrain.eligible(db, request.app.state.settings)
    summary["job_running"] = request.app.state.jobs.busy(db)
    summary["rules"] = ["Photos only (not videos)", "Every detection reviewed by an expert as clear, with a decisive label",
                        "Expert check confirms 0 missed inflorescences", f"Only {', '.join(request.app.state.settings.retrain_data_classes)} estates",
                        "Split by palm: 70 % train, 10 % validation, 20 % local test", "Result is a candidate - activation needs an admin"]
    return summary


class RetrainIn(BaseModel):
    aug: str = Field(default="basic", pattern="^(basic|strong)$")
    epochs: int = Field(default=8, ge=1, le=40)


@router.post("/retrain", status_code=202)
def start_retrain(body: RetrainIn, request: Request, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    st = request.app.state
    if st.jobs.busy(db):
        raise HTTPException(409, "a retraining job is already running")
    items, summary = retrain.eligible(db, st.settings)
    if not summary["ready"]:
        raise HTTPException(422, f"not enough expert-verified photos: {summary['eligible_images']} of {summary['minimum_required']} needed")
    name = datetime.now(timezone.utc).strftime("retrain_%Y%m%d_%H%M%S")
    local = retrain.export(items, st.settings, f"local_{name}")
    job = TrainingJob(run_name=name, local_dataset=str(local), data_summary=summary, recipe={"aug": body.aug, "epochs": body.epochs},
                      created_by=admin.id)
    db.add(job); db.flush(); audit(db, admin, "start_retrain", "training_job", job.id, images=summary["eligible_images"]); db.commit()
    st.jobs.start(job.id, sync=getattr(st, "sync_jobs", False))
    return {"id": job.id, "status": "queued", "run_name": name}


@router.get("/retrain/jobs")
def jobs(request: Request, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    jm = request.app.state.jobs
    return [{"id": j.id, "status": j.status, "stage": jm.stage(j) if j.status == "running" else j.stage, "run_name": j.run_name,
             "data_summary": j.data_summary, "recipe": j.recipe, "error": j.error, "created_at": j.created_at.isoformat(),
             "finished_at": j.finished_at.isoformat() if j.finished_at else None, "model_version_id": j.model_version_id}
            for j in db.scalars(select(TrainingJob).order_by(TrainingJob.id.desc()).limit(20))]


class ActivateIn(BaseModel):
    confirm: bool
    note: str = Field(default="", max_length=1000)


@router.post("/models/{mv_id}/activate")
def activate(mv_id: int, body: ActivateIn, request: Request, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    st = request.app.state
    if not body.confirm:
        raise HTTPException(422, "activation must be confirmed")
    mv = db.get(ModelVersion, mv_id)
    if mv is None:
        raise HTTPException(404, "model version not found")
    if st.worker and st.worker.mv == mv.id:
        raise HTTPException(409, "this model is already live")
    if not mv.run_dir or not Path(mv.run_dir, "best.pt").exists():
        raise HTTPException(409, "model files are missing - cannot activate")
    try:
        det = st.detector_factory(Path(mv.run_dir))
    except Exception as e:
        raise HTTPException(500, f"model could not be loaded: {e}")
    for other in db.scalars(select(ModelVersion).where(ModelVersion.lifecycle == "active", ModelVersion.id != mv.id)):
        other.lifecycle = "retired"
    mv.lifecycle = "active"; mv.activated_at = datetime.now(timezone.utc); mv.activated_by = admin.id
    if body.note:
        mv.notes = (mv.notes + "\n" if mv.notes else "") + f"activation note: {body.note}"
    audit(db, admin, "activate_model", "model_version", mv.id, previous=st.worker.mv if st.worker else None, note=body.note)
    db.commit()
    st.detector = det
    if st.worker:
        st.worker.detector, st.worker.mv = det, mv.id
    return mv_out(mv, mv.id)
