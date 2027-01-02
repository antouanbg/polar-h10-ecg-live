"""Връзка лекар-пациент, двата начина: (а) пациентът кани лекар с код; (б) лекарят създава пациента.
И в двата случая се записва съгласие на пациента, а той може да спре достъпа по всяко време."""
import datetime as dt
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..models import CareLink, Invite, Patient, User, now
from ..security import audit, current_user, hash_password, new_code, sha

router = APIRouter(tags=['лекар и пациент'])


def _aware(t):
    """SQLite връща часа без зона; PostgreSQL - със зона."""
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _need(user, role):
    if user.role != role: raise HTTPException(403, 'само за ' + ('пациент' if role == 'patient' else 'лекар'))


def _doctor(user):
    _need(user, 'doctor')
    if not user.verified: raise HTTPException(403, 'акаунтът на лекаря още не е одобрен от администратор')


def _my_patient(db, user):
    _need(user, 'patient')
    return db.query(Patient).filter(Patient.user_id == user.id).one()


# ---------- (а) пациентът кани лекар ----------
@router.post('/invites', status_code=201)
def create_invite(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _my_patient(db, user); code = new_code()
    db.add(Invite(patient_id=p.id, code_hash=sha(code), expires_at=now() + dt.timedelta(days=settings.invite_days)))
    audit(db, user, 'invite_create', p.id); db.commit()
    return {'code': code, 'valid_days': settings.invite_days}      # кодът се показва само веднъж


class AcceptIn(BaseModel):
    code: str = Field(min_length=6, max_length=32)


@router.post('/invites/accept')
def accept_invite(body: AcceptIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _doctor(user)
    inv = db.query(Invite).filter(Invite.code_hash == sha(body.code.strip().upper())).first()
    if inv is None or inv.used_at is not None or _aware(inv.expires_at) < now(): raise HTTPException(404, 'кодът е невалиден, използван или изтекъл')
    link = db.query(CareLink).filter(CareLink.doctor_id == user.id, CareLink.patient_id == inv.patient_id).first()
    if link is None: link = CareLink(doctor_id=user.id, patient_id=inv.patient_id, origin='patient_invite')
    link.status = 'active'; link.consent_at = inv.created_at; link.ended_at = None      # поканата е съгласието на пациента
    inv.used_at = now(); db.add_all([link, inv]); audit(db, user, 'invite_accept', inv.patient_id); db.commit()
    return {'patient_id': inv.patient_id, 'status': link.status}


# ---------- (б) лекарят създава пациента ----------
class NewPatientIn(BaseModel):
    email: EmailStr
    name: str = Field(default='', max_length=200)
    lang: str = Field(default='bg', pattern='^(bg|en)$')


@router.post('/doctor/patients', status_code=201)
def doctor_creates_patient(body: NewPatientIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _doctor(user); email = body.email.lower()
    if db.query(User).filter(User.email == email).first(): raise HTTPException(409, 'този имейл вече е регистриран - пациентът да ви покани с код')
    temp = new_code(12)
    u = User(email=email, password_hash=hash_password(temp), role='patient', name=body.name, lang=body.lang, verified=True, must_change_password=True)
    db.add(u); db.flush(); p = Patient(user_id=u.id); db.add(p); db.flush()
    db.add(CareLink(doctor_id=user.id, patient_id=p.id, origin='doctor_created', status='pending'))   # действа след съгласие на пациента
    audit(db, user, 'patient_create', p.id); db.commit()
    return {'patient_id': p.id, 'temporary_password': temp, 'note': 'Паролата се показва само веднъж. Връзката действа, след като пациентът влезе и я потвърди.'}


@router.get('/doctor/patients')
def my_patients(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _doctor(user)
    rows = db.query(CareLink, Patient, User).join(Patient, CareLink.patient_id == Patient.id).join(User, Patient.user_id == User.id) \
        .filter(CareLink.doctor_id == user.id, CareLink.status != 'revoked').all()
    return [{'patient_id': p.id, 'name': u.name, 'email': u.email, 'status': l.status, 'origin': l.origin, 'since': l.consent_at} for l, p, u in rows]


# ---------- пациентът управлява достъпа ----------
@router.get('/me/doctors')
def my_doctors(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _my_patient(db, user)
    rows = db.query(CareLink, User).join(User, CareLink.doctor_id == User.id).filter(CareLink.patient_id == p.id).all()
    return [{'link_id': l.id, 'doctor': u.name or u.email, 'status': l.status, 'origin': l.origin, 'since': l.consent_at, 'ended': l.ended_at} for l, u in rows]


def _link(db, user, link_id):
    p = _my_patient(db, user); l = db.get(CareLink, link_id)
    if l is None or l.patient_id != p.id: raise HTTPException(404, 'няма такава връзка')
    return p, l


@router.post('/me/doctors/{link_id}/confirm')
def confirm_link(link_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p, l = _link(db, user, link_id)
    if l.status != 'pending': raise HTTPException(409, 'връзката не чака потвърждение')
    l.status = 'active'; l.consent_at = now(); db.add(l); audit(db, user, 'link_confirm', p.id, str(l.doctor_id)); db.commit()
    return {'status': l.status}


@router.post('/me/doctors/{link_id}/revoke')
def revoke_link(link_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p, l = _link(db, user, link_id)
    l.status = 'revoked'; l.ended_at = now(); db.add(l); audit(db, user, 'link_revoke', p.id, str(l.doctor_id)); db.commit()
    return {'status': l.status}


# ---------- администратор ----------
@router.get('/admin/doctors')
def list_doctors(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _need_admin(user)
    return [{'id': u.id, 'email': u.email, 'name': u.name, 'verified': u.verified} for u in db.query(User).filter(User.role == 'doctor').all()]


@router.post('/admin/doctors/{doctor_id}/verify')
def verify_doctor(doctor_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _need_admin(user); d = db.get(User, doctor_id)
    if d is None or d.role != 'doctor': raise HTTPException(404, 'няма такъв лекар')
    d.verified = True; db.add(d); audit(db, user, 'doctor_verify', detail=str(d.id)); db.commit()
    return {'id': d.id, 'verified': True}


def _need_admin(user):
    if user.role != 'admin': raise HTTPException(403, 'само за администратор')
