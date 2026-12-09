"""Request dependencies: DB session, current user, role checks, audit logging."""
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, Request

from .models import AuditLog, SessionToken, User
from .security import token_hash


def get_db(request: Request):
    db = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()


def current_user(authorization: str | None = Header(default=None), db=Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "not signed in")
    st = db.get(SessionToken, token_hash(authorization[7:].strip()))
    if st is None or st.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc) or not st.user.active:
        raise HTTPException(401, "session expired - please sign in again")
    return st.user


def require_roles(*roles):
    """Role gate. Accepts product names too: manager == agronomist, worker == field."""
    from .models import normalise_role
    allowed = {normalise_role(r) for r in roles}

    def dep(user: User = Depends(current_user)) -> User:
        if normalise_role(user.role) not in allowed:
            raise HTTPException(403, f"this action needs role: {', '.join(roles)}")
        return user
    return dep


def audit(db, user, action, entity, entity_id=None, **detail):
    db.add(AuditLog(user_id=user.id if user else None, action=action, entity=entity, entity_id=entity_id, detail=detail))
