from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..models import Patient, User
from ..security import audit, check_password, current_user, hash_password, make_token, read_token

router = APIRouter(prefix='/auth', tags=['вход'])


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    role: str = Field(pattern='^(patient|doctor)$')
    name: str = Field(default='', max_length=200)
    lang: str = Field(default='bg', pattern='^(bg|en)$')


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class PasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=10, max_length=200)


def tokens(u):
    return {'access_token': make_token(u), 'refresh_token': make_token(u, 'refresh'), 'token_type': 'bearer', 'role': u.role,
            'must_change_password': u.must_change_password}


@router.post('/register', status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.query(User).filter(User.email == email).first(): raise HTTPException(409, 'този имейл вече е регистриран')
    role = 'admin' if settings.admin_email and email == settings.admin_email.lower() else body.role
    u = User(email=email, password_hash=hash_password(body.password), role=role, name=body.name, lang=body.lang, verified=(role != 'doctor'))
    db.add(u); db.flush()
    if role == 'patient': db.add(Patient(user_id=u.id))
    audit(db, u, 'register', detail=role); db.commit()
    return {'id': u.id, 'role': u.role, 'verified': u.verified, **tokens(u)}


@router.post('/login')
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.query(User).filter(User.email == body.email.lower()).first()
    if u is None or not check_password(u.password_hash, body.password): raise HTTPException(401, 'грешен имейл или парола')
    audit(db, u, 'login'); db.commit()
    return tokens(u)


@router.post('/refresh')
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    u = db.get(User, int(read_token(body.refresh_token, 'refresh')['sub']))
    if u is None: raise HTTPException(401, 'няма такъв потребител')
    return tokens(u)


@router.post('/password')
def change_password(body: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not check_password(user.password_hash, body.old_password): raise HTTPException(401, 'старата парола не е вярна')
    user.password_hash = hash_password(body.new_password); user.must_change_password = False
    db.add(user); audit(db, user, 'password_change'); db.commit()
    return {'ok': True}


@router.get('/me')
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.query(Patient).filter(Patient.user_id == user.id).first()
    return {'id': user.id, 'email': user.email, 'role': user.role, 'name': user.name, 'lang': user.lang, 'verified': user.verified,
            'patient_id': p.id if p else None, 'must_change_password': user.must_change_password}
