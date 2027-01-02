"""Пароли (Argon2), токени (JWT) и права върху пациент."""
import datetime as dt, hashlib, secrets
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from .config import settings
from .db import get_db
from .models import AuditLog, CareLink, Patient, User

_ph = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)


def hash_password(p): return _ph.hash(p)


def check_password(h, p):
    try: return _ph.verify(h, p)
    except (VerifyMismatchError, Exception): return False


def sha(text): return hashlib.sha256(text.encode()).hexdigest()


def new_code(n=10):
    """Код за покана или временна парола: без лесно бъркани знаци."""
    return ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(n))


def make_token(user, kind='access'):
    life = dt.timedelta(minutes=settings.access_minutes) if kind == 'access' else dt.timedelta(days=settings.refresh_days)
    now = dt.datetime.now(dt.timezone.utc)
    return jwt.encode({'sub': str(user.id), 'role': user.role, 'kind': kind, 'iat': now, 'exp': now + life}, settings.secret, algorithm='HS256')


def read_token(token, kind='access'):
    try: d = jwt.decode(token, settings.secret, algorithms=['HS256'])
    except jwt.PyJWTError: raise HTTPException(401, 'невалиден или изтекъл токен')
    if d.get('kind') != kind: raise HTTPException(401, 'грешен вид токен')
    return d


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)) -> User:
    if cred is None: raise HTTPException(401, 'нужен е вход')
    u = db.get(User, int(read_token(cred.credentials)['sub']))
    if u is None: raise HTTPException(401, 'няма такъв потребител')
    return u


def audit(db, user, action, patient_id=None, detail=''):
    db.add(AuditLog(user_id=user.id if user else None, patient_id=patient_id, action=action, detail=detail[:500]))


def patient_for(db: Session, user: User, patient_id: int | None = None) -> Patient:
    """Пациентът, върху който потребителят има право: своят (пациент), или пациент с действаща връзка (лекар)."""
    if user.role == 'patient':
        p = db.query(Patient).filter(Patient.user_id == user.id).first()
        if p is None or (patient_id is not None and patient_id != p.id): raise HTTPException(403, 'няма достъп до този пациент')
        return p
    if patient_id is None: raise HTTPException(400, 'посочи patient_id')
    p = db.get(Patient, patient_id)
    if p is None: raise HTTPException(404, 'няма такъв пациент')
    # администраторът управлява акаунти, но няма достъп до здравните данни на пациентите
    if user.role == 'doctor':
        link = db.query(CareLink).filter(CareLink.doctor_id == user.id, CareLink.patient_id == p.id, CareLink.status == 'active').first()
        if link is not None: return p
    raise HTTPException(403, 'няма достъп до този пациент')
