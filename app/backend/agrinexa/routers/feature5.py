"""Module 5 (Plantation Network) API: cross-estate overview, FedRidge rounds, edge packages and edge nodes.

Controls: every write needs a role (benchmark / node registration / model assignment / federated preview:
agronomist or admin; promoting a FedRidge candidate and deleting a node: admin only; heartbeats: any role)
and is written to the audit log. Promoted models are CANDIDATES; activation stays a separate admin step.
"""
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import feature5_service as f5
from ..deps import audit, current_user, get_db, require_roles
from ..models_f5 import EdgeNode, FederatedSyncRound

router = APIRouter(prefix="/api/feature5")
MANAGERS = ("admin", "manager", "agronomist")


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except f5.NetworkError as e:
        raise HTTPException(e.status, str(e)) from e


def _node(db, node_id: int) -> EdgeNode:
    n = db.get(EdgeNode, node_id)
    if n is None:
        raise HTTPException(404, "edge node not found")
    return n


@router.get("/overview")
def overview(request: Request, user=Depends(current_user), db=Depends(get_db)):
    return f5.get_network_overview(db, request.app.state.settings)


# ------------------------------------------------------------------ edge packages
@router.get("/edge/packages")
def packages(request: Request, user=Depends(current_user), db=Depends(get_db)):
    return f5.get_edge_packages(db, request.app.state.settings, request.app.state.detector)


@router.get("/edge/manifest")
def manifest(request: Request, feature: str = Query(...), node_id: int | None = None, kind: str | None = None,
             user=Depends(current_user), db=Depends(get_db)):
    if kind not in (None, "monthly", "annual"):
        raise HTTPException(422, "kind must be monthly or annual")
    node = _node(db, node_id) if node_id is not None else None
    body = _call(f5.build_edge_manifest, db, feature, node, request.app.state.settings, kind)
    name = f"agrinexa_{feature}{'_' + body.get('kind', '') if body.get('kind') else ''}{'_' + node.node_code if node else ''}_manifest.json"
    return Response(json.dumps(body, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/edge/benchmark")
def run_benchmark(request: Request, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    out = f5.benchmark(db, user, request.app.state.settings, request.app.state.detector)
    audit(db, user, "benchmark", "m5_edge", None, ridge=[{k: r.get(k) for k in ("kind", "single_median_us")} for r in out["ridge"]])
    db.commit()
    return out


# ------------------------------------------------------------------ nodes
@router.get("/nodes")
def list_nodes(estate_id: int | None = None, user=Depends(current_user), db=Depends(get_db)):
    q = select(EdgeNode).order_by(EdgeNode.estate_id, EdgeNode.node_code)
    if estate_id is not None:
        q = q.where(EdgeNode.estate_id == estate_id)
    return [f5.node_out(n) for n in db.scalars(q)]


class NodeIn(BaseModel):
    estate_id: int
    block_id: int | None = None
    node_code: str = Field(min_length=1, max_length=64)
    device_tier: str
    notes: str = Field(default="", max_length=1000)


@router.post("/nodes", status_code=201)
def create_node(body: NodeIn, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    n = _call(f5.register_edge_node, db, user, body.estate_id, body.block_id, body.node_code, body.device_tier, body.notes)
    audit(db, user, "create", "m5_edge_node", n.id, node_code=n.node_code, tier=n.device_tier, estate_id=n.estate_id)
    db.commit()
    return f5.node_out(n)


class AssignIn(BaseModel):
    feature: str
    model_sha256: str = Field(min_length=64, max_length=64)
    kind: str | None = None


@router.patch("/nodes/{node_id}/assign")
def assign(node_id: int, body: AssignIn, request: Request, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    n = _node(db, node_id)
    before = n.assigned_model_sha256
    _call(f5.assign_edge_model, db, user, n, body.feature, body.model_sha256, request.app.state.settings, body.kind)
    audit(db, user, "assign_model", "m5_edge_node", n.id, feature=n.assigned_feature, model=n.assigned_model_name,
          sha256=n.assigned_model_sha256, previous_sha256=before)
    db.commit()
    return f5.node_out(n)


class HeartbeatIn(BaseModel):
    latency_ms: float | None = Field(default=None, ge=0)
    fps: float | None = Field(default=None, ge=0)
    offline_queue_count: int | None = Field(default=None, ge=0, le=1_000_000)
    model_sha256: str | None = Field(default=None, max_length=64)


@router.post("/nodes/{node_id}/heartbeat")
def heartbeat(node_id: int, body: HeartbeatIn, user=Depends(require_roles("admin", "manager", "agronomist", "worker")), db=Depends(get_db)):
    n = _node(db, node_id)
    _call(f5.record_heartbeat, db, user, n, body.latency_ms, body.fps, body.offline_queue_count, body.model_sha256)
    audit(db, user, "heartbeat", "m5_edge_node", n.id, latency_ms=body.latency_ms, fps=body.fps,
          offline_queue_count=body.offline_queue_count, model_sha256=body.model_sha256)
    db.commit()
    return f5.node_out(n)


@router.delete("/nodes/{node_id}", status_code=204)
def delete_node(node_id: int, user=Depends(require_roles("admin")), db=Depends(get_db)):
    n = _node(db, node_id)
    audit(db, user, "delete", "m5_edge_node", n.id, node_code=n.node_code, estate_id=n.estate_id)
    db.delete(n); db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ federated rounds
@router.get("/federated/rounds")
def rounds(user=Depends(current_user), db=Depends(get_db)):
    return [f5.round_out(r) for r in db.scalars(select(FederatedSyncRound).order_by(FederatedSyncRound.id.desc()).limit(50))]


class FedIn(BaseModel):
    estate_ids: list[int]
    alpha: float = 10.0
    promote: bool = False


@router.post("/federated/run", status_code=201)
def run_round(body: FedIn, request: Request, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    if body.promote and user.role != "admin":
        raise HTTPException(403, "saving a candidate model needs role: admin")
    out = _call(f5.run_federated_ridge_round, db, user, body.estate_ids, body.alpha, body.promote, request.app.state.settings)
    audit(db, user, "promote" if body.promote else "preview", "m5_fed_round", out["id"], estates=out["estate_ids"],
          alpha=out["alpha"], weights_sha256=out["weights_sha256"], max_diff=out["max_diff_vs_pooled"],
          model_version_id=out["model_version_id"])
    db.commit()
    return out
