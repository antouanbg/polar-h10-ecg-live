import hashlib, os, uuid
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..models import Job, Recording, Report, User
from ..security import audit, current_user, patient_for

router = APIRouter(tags=['записи и доклади'])


@router.post('/recordings', status_code=201)
def upload(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Качване на запис (ZIP от [ ЗАПИСИ ] или PolarH10_ecg_*.csv). Качва само пациентът, за себе си."""
    if user.role != 'patient': raise HTTPException(403, 'записи качва само пациентът')
    p = patient_for(db, user)
    name = os.path.basename(file.filename or 'zapis')
    if not name.lower().endswith(('.zip', '.csv')): raise HTTPException(415, 'приема се ZIP или CSV')
    folder = os.path.join(settings.data_dir, str(p.id)); os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, uuid.uuid4().hex + os.path.splitext(name)[1].lower())
    h = hashlib.sha256(); size = 0; limit = settings.max_upload_mb * 1024 * 1024
    with open(path, 'wb') as out:
        while True:
            chunk = file.file.read(1024 * 1024)
            if not chunk: break
            size += len(chunk)
            if size > limit:
                out.close(); os.remove(path); raise HTTPException(413, 'файлът е над %d MB' % settings.max_upload_mb)
            h.update(chunk); out.write(chunk)
    if size == 0: os.remove(path); raise HTTPException(400, 'празен файл')
    dup = db.query(Recording).filter(Recording.patient_id == p.id, Recording.sha256 == h.hexdigest()).first()
    if dup is not None:
        os.remove(path); return {'id': dup.id, 'status': dup.status, 'duplicate': True}
    rec = Recording(patient_id=p.id, filename=name, path=path, size=size, sha256=h.hexdigest())
    db.add(rec); db.flush(); db.add(Job(recording_id=rec.id)); audit(db, user, 'recording_upload', p.id, name); db.commit()
    return {'id': rec.id, 'status': rec.status, 'duplicate': False}


def _rec(r):
    return {'id': r.id, 'filename': r.filename, 'size': r.size, 'status': r.status, 'error': r.error, 'start': r.started_at, 'end': r.ended_at,
            'has_acc': r.has_acc, 'uploaded': r.uploaded_at}


@router.get('/recordings')
def list_recordings(patient_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = patient_for(db, user, patient_id)
    return [_rec(r) for r in db.query(Recording).filter(Recording.patient_id == p.id).order_by(Recording.id.desc()).all()]


@router.get('/reports')
def list_reports(kind: str = 'import', patient_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = patient_for(db, user, patient_id)
    rows = db.query(Report).filter(Report.patient_id == p.id, Report.kind == kind).order_by(Report.period_start.desc()).all()
    if user.role != 'patient': audit(db, user, 'reports_list', p.id, kind); db.commit()
    return [{'id': r.id, 'kind': r.kind, 'recording_id': r.recording_id, 'start': r.period_start, 'end': r.period_end,
             'burden_pct': r.data.get('burden_pct'), 'beats': r.data.get('beats'), 'weak': r.data.get('weak'), 'alarms': len(r.data.get('alarms', []))} for r in rows]


@router.get('/reports/{report_id}')
def get_report(report_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if r is None: raise HTTPException(404, 'няма такъв доклад')
    p = patient_for(db, user, r.patient_id)
    if user.role != 'patient': audit(db, user, 'report_read', p.id, str(r.id)); db.commit()
    return {'id': r.id, 'kind': r.kind, 'patient_id': r.patient_id, 'recording_id': r.recording_id, 'start': r.period_start, 'end': r.period_end,
            'created': r.created_at, 'data': r.data}
