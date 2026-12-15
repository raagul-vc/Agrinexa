"""Common platform API: auth, users, plantation context (estates / blocks / palms), health."""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..deps import audit, current_user, get_db, require_roles
from .. import weather
from ..models import DATA_CLASSES, ROLE_LABELS, ROLES, WORKER_TEAMS, normalise_role, Block, Estate, Palm, SessionToken, User, WeatherDaily
from ..security import hash_password, new_token, token_hash, verify_password

router = APIRouter(prefix="/api")


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    portal_role: str | None = Field(default=None, max_length=32)   # portal chosen on the sign-in page


def user_out(u: User):
    worker = normalise_role(u.role) == "worker"
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": normalise_role(u.role),
            "role_label": ROLE_LABELS.get(u.role, u.role), "team": u.team if worker else None,
            "team_label": WORKER_TEAMS.get(u.team) if worker and u.team else None}


def _team(role: str, team: str | None) -> str | None:
    """Teams apply to workers only; "" clears it. Unknown teams are rejected."""
    if not team or role != "worker":
        return None
    if team not in WORKER_TEAMS:
        raise HTTPException(422, f"team must be one of {', '.join(WORKER_TEAMS)}")
    return team


@router.get("/health")
def health(request: Request):
    det = request.app.state.detector
    clf = getattr(request.app.state, "sex_classifier", None)
    return {"status": "ok", "model_loaded": det is not None, "model": det.info.name if det else None,
            "sex_model": clf.info["name"] if clf else None,
            "modules": {"m1": True, "m2": True, "m3": True, "m4": True, "m5": request.app.state.settings.enable_module_5},
            "yield": True}


class SetupIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(default="", max_length=128)
    password: str = Field(min_length=10, max_length=256)


@router.get("/setup/status")
def setup_status(db=Depends(get_db)):
    """First run: true only while the database has no users at all."""
    return {"needs_setup": db.scalar(select(User.id).limit(1)) is None}


@router.post("/setup", status_code=201)
def first_admin(body: SetupIn, request: Request, db=Depends(get_db)):
    """Create the FIRST administrator. Refused as soon as any user exists (cannot be used to add more admins)."""
    if db.scalar(select(User.id).limit(1)) is not None:
        raise HTTPException(409, "setup already completed - sign in instead")
    u = User(username=body.username, full_name=body.full_name, password_hash=hash_password(body.password), role="admin")
    db.add(u); db.flush()
    audit(db, u, "first_admin_setup", "user", u.id)
    tok, h = new_token()
    db.add(SessionToken(token_hash=h, user_id=u.id,
                        expires_at=datetime.now(timezone.utc) + timedelta(hours=request.app.state.settings.session_hours)))
    db.commit()
    return {"token": tok, "user": user_out(u)}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db=Depends(get_db)):
    u = db.scalar(select(User).where(User.username == body.username))
    if u is None or not u.active or not verify_password(body.password, u.password_hash):
        audit(db, None, "login_failed", "user", detail_username=body.username[:64]); db.commit()
        raise HTTPException(401, "wrong username or password")
    if body.portal_role is not None:
        wanted, actual = normalise_role(body.portal_role), normalise_role(u.role)
        if wanted not in ROLES or wanted != actual:
            audit(db, u, "login_portal_mismatch", "user", u.id, portal=body.portal_role[:32], role=actual); db.commit()
            raise HTTPException(403, f"This account is registered as {ROLE_LABELS.get(actual, actual)}, not "
                                     f"{ROLE_LABELS.get(wanted, wanted)}. Select the {ROLE_LABELS.get(actual, actual)} portal to sign in.")
    tok, h = new_token()
    db.add(SessionToken(token_hash=h, user_id=u.id,
                        expires_at=datetime.now(timezone.utc) + timedelta(hours=request.app.state.settings.session_hours)))
    audit(db, u, "login", "user", u.id); db.commit()
    return {"token": tok, "user": user_out(u)}


@router.post("/auth/logout")
def logout(request: Request, user=Depends(current_user), db=Depends(get_db)):
    st = db.get(SessionToken, token_hash(request.headers["authorization"][7:].strip()))
    if st:
        db.delete(st)
    audit(db, user, "logout", "user", user.id); db.commit()
    return {"ok": True}


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return user_out(user)


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(default="", max_length=128)
    password: str = Field(min_length=10, max_length=256)
    role: str
    team: str | None = Field(default=None, max_length=32)


@router.post("/users", status_code=201)
def create_user(body: UserIn, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    body.role = normalise_role(body.role)
    if body.role not in ROLES:
        raise HTTPException(422, f"role must be one of {ROLES}")
    u = User(username=body.username, full_name=body.full_name, password_hash=hash_password(body.password), role=body.role,
             team=_team(body.role, body.team))
    db.add(u)
    try:
        db.flush()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "username already exists")
    audit(db, admin, "create_user", "user", u.id, role=body.role, team=u.team); db.commit()
    return user_out(u)


@router.get("/users")
def list_users(admin=Depends(require_roles("admin")), db=Depends(get_db)):
    return [user_out(u) | {"active": u.active} for u in db.scalars(select(User).order_by(User.username))]


class UserPatch(BaseModel):
    active: bool | None = None
    role: str | None = None
    full_name: str | None = Field(default=None, max_length=128)
    team: str | None = Field(default=None, max_length=32)   # "" clears the team


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "user not found")
    if body.role is not None:
        body.role = normalise_role(body.role)
    if body.role is not None and body.role not in ROLES:
        raise HTTPException(422, f"role must be one of {ROLES}")
    if u.id == admin.id and (body.active is False or (body.role is not None and body.role != "admin")):
        raise HTTPException(409, "cannot disable or demote your own admin account")
    for k, v in body.model_dump(exclude_none=True, exclude={"team"}).items():
        setattr(u, k, v)
    if body.team is not None:
        u.team = _team(normalise_role(u.role), body.team)
    if normalise_role(u.role) != "worker":
        u.team = None
    if body.active is False:
        db.query(SessionToken).filter(SessionToken.user_id == u.id).delete()
    audit(db, admin, "update_user", "user", u.id, **body.model_dump(exclude_none=True)); db.commit()
    return user_out(u) | {"active": u.active}


# ---------- plantation context ----------
class EstateIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    region: str = Field(default="", max_length=128)
    country: str = Field(default="", max_length=64)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    data_class: str = "real"


class BlockIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    planting_year: int | None = Field(default=None, ge=1900, le=2100)
    area_ha: float | None = Field(default=None, gt=0)


def estate_out(e: Estate):
    return {"id": e.id, "name": e.name, "region": e.region, "country": e.country, "latitude": e.latitude,
            "longitude": e.longitude, "data_class": e.data_class,
            "blocks": [{"id": b.id, "code": b.code, "planting_year": b.planting_year, "area_ha": b.area_ha}
                       for b in sorted(e.blocks, key=lambda b: b.code)]}


@router.get("/estates")
def list_estates(user=Depends(current_user), db=Depends(get_db)):
    return [estate_out(e) for e in db.scalars(select(Estate).order_by(Estate.name))]


@router.post("/estates", status_code=201)
def create_estate(body: EstateIn, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    if body.data_class not in DATA_CLASSES:
        raise HTTPException(422, f"data_class must be one of {DATA_CLASSES}")
    e = Estate(**body.model_dump()); db.add(e)
    try:
        db.flush()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "estate name already exists")
    audit(db, admin, "create_estate", "estate", e.id); db.commit()
    return estate_out(e)


@router.post("/estates/{estate_id}/blocks", status_code=201)
def create_block(estate_id: int, body: BlockIn, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    if db.get(Estate, estate_id) is None:
        raise HTTPException(404, "estate not found")
    b = Block(estate_id=estate_id, **body.model_dump()); db.add(b)
    try:
        db.flush()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "block code already exists in this estate")
    audit(db, admin, "create_block", "block", b.id); db.commit()
    return {"id": b.id, "code": b.code, "planting_year": b.planting_year, "area_ha": b.area_ha}


class EstatePatch(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    region: str | None = Field(default=None, max_length=128)
    country: str | None = Field(default=None, max_length=64)


@router.patch("/estates/{estate_id}")
def patch_estate(estate_id: int, body: EstatePatch, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    e = db.get(Estate, estate_id)
    if e is None:
        raise HTTPException(404, "estate not found")
    if (body.latitude is None) != (body.longitude is None):
        raise HTTPException(422, "give both latitude and longitude")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(e, k, v)
    if body.latitude is not None:  # coordinates changed -> cached weather belongs to the old point
        db.query(WeatherDaily).filter(WeatherDaily.estate_id == e.id).delete()
    audit(db, admin, "update_estate", "estate", e.id, **body.model_dump(exclude_none=True)); db.commit()
    return estate_out(e)


@router.get("/weather/estates/{estate_id}")
def estate_weather(estate_id: int, request: Request, end: date, days: int = Query(default=7, ge=1, le=31),
                   user=Depends(current_user), db=Depends(get_db)):
    e = db.get(Estate, estate_id)
    if e is None:
        raise HTTPException(404, "estate not found")
    return weather.get_window(db, e, end, days, request.app.state.settings,
                              fetch=getattr(request.app.state, "weather_fetch", weather.http_fetch))


@router.get("/blocks/{block_id}/palms")
def list_palms(block_id: int, user=Depends(current_user), db=Depends(get_db)):
    return [{"id": p.id, "tag": p.tag} for p in db.scalars(select(Palm).where(Palm.block_id == block_id).order_by(Palm.tag))]
