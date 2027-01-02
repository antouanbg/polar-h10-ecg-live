"""Таблици за етап 1: потребители, пациенти, връзки лекар-пациент, покани, записи, задачи, резултати, доклади, дневник.
Останалите от дизайна (съгласия, облак, назначения, напомняния, външни уреди) идват с миграции в следващите етапи."""
import datetime as dt
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def now():
    return dt.datetime.now(dt.timezone.utc)


class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))                 # patient | doctor | admin
    name: Mapped[str] = mapped_column(String(200), default='')
    lang: Mapped[str] = mapped_column(String(8), default='bg')
    verified: Mapped[bool] = mapped_column(Boolean, default=False)   # за лекар: одобрен от администратор
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    patient: Mapped['Patient'] = relationship(back_populates='user', uselist=False)


class Patient(Base):
    __tablename__ = 'patients'
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), unique=True)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sex: Mapped[str | None] = mapped_column(String(8), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default='')
    user: Mapped[User] = relationship(back_populates='patient')


class CareLink(Base):
    """Кой лекар вижда кой пациент. Действа само в състояние active; пациентът може да я прекрати."""
    __tablename__ = 'care_links'
    __table_args__ = (UniqueConstraint('doctor_id', 'patient_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey('users.id'), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey('patients.id'), index=True)
    origin: Mapped[str] = mapped_column(String(24))               # patient_invite | doctor_created
    status: Mapped[str] = mapped_column(String(16), default='pending')   # pending | active | revoked
    consent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Invite(Base):
    """Еднократна покана от пациент към лекар: пази се само отпечатък на кода."""
    __tablename__ = 'invites'
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey('patients.id'), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class Recording(Base):
    __tablename__ = 'recordings'
    __table_args__ = (UniqueConstraint('patient_id', 'sha256'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey('patients.id'), index=True)
    device: Mapped[str] = mapped_column(String(32), default='polar_h10')
    filename: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(String(500))                # къде е файлът на сървъра
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    has_acc: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default='queued')    # queued | running | done | failed
    error: Mapped[str] = mapped_column(Text, default='')
    uploaded_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class Job(Base):
    """Опашката за смятане (таблица в базата, без отделна услуга)."""
    __tablename__ = 'jobs'
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(24), default='analyse')
    recording_id: Mapped[int] = mapped_column(ForeignKey('recordings.id'), index=True)
    status: Mapped[str] = mapped_column(String(16), default='queued', index=True)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Analysis(Base):
    __tablename__ = 'analyses'
    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey('recordings.id'), index=True)
    engine: Mapped[str] = mapped_column(String(64))               # отпечатък на ecg_live.py и моделите
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class Report(Base):
    __tablename__ = 'reports'
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey('patients.id'), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)      # import | day | week | month
    recording_id: Mapped[int | None] = mapped_column(ForeignKey('recordings.id'), nullable=True)
    period_start: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    period_end: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditLog(Base):
    __tablename__ = 'audit_log'
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    patient_id: Mapped[int | None] = mapped_column(ForeignKey('patients.id'), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(48))
    detail: Mapped[str] = mapped_column(String(500), default='')
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
