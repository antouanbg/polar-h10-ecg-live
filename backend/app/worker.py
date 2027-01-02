"""Работник: взима чакащите задачи от таблицата jobs, смята записа и прави доклада за внасянето.
Пуска се като отделен контейнер (python -m app.worker); в пробите се вика process_pending() направо."""
import datetime as dt, time, traceback
from sqlalchemy import select
from .analysis import analyse
from .db import SessionLocal
from .models import Analysis, Job, Recording, Report, now

MAX_TRIES = 2


def _take(db):
    q = select(Job).where(Job.status == 'queued').order_by(Job.id).limit(1)
    if db.bind.dialect.name == 'postgresql': q = q.with_for_update(skip_locked=True)     # няколко работници не взимат една и съща задача
    job = db.execute(q).scalars().first()
    if job is None: return None
    job.status = 'running'; job.started_at = now(); job.tries += 1
    rec = db.get(Recording, job.recording_id); rec.status = 'running'
    db.add_all([job, rec]); db.commit()
    return job.id


def process_one():
    with SessionLocal() as db:
        jid = _take(db)
        if jid is None: return False
        job = db.get(Job, jid); rec = db.get(Recording, job.recording_id)
        try:
            res = analyse(rec.path)
            start = dt.datetime.fromisoformat(res['start']); end = dt.datetime.fromisoformat(res['end'])
            rec.started_at = start; rec.ended_at = end; rec.has_acc = res['has_acc']; rec.status = 'done'; rec.error = ''
            db.add(Analysis(recording_id=rec.id, engine=res['engine'], result=res))
            old = db.query(Report).filter(Report.recording_id == rec.id, Report.kind == 'import').all()
            for r in old: db.delete(r)                       # пресмятане наново: докладът за внасянето се заменя
            db.add(Report(patient_id=rec.patient_id, kind='import', recording_id=rec.id, period_start=start, period_end=end, data=res))
            job.status = 'done'; job.finished_at = now(); job.error = ''
        except Exception as e:
            msg = ('%s: %s' % (type(e).__name__, e))[:1000]
            job.error = msg + '\n' + traceback.format_exc()[-1500:]
            if job.tries < MAX_TRIES: job.status = 'queued'; rec.status = 'queued'
            else: job.status = 'failed'; job.finished_at = now(); rec.status = 'failed'; rec.error = msg
        db.add_all([job, rec]); db.commit()
        return True


def process_pending(limit=100):
    n = 0
    while n < limit and process_one(): n += 1
    return n


def main():
    print('работникът чака задачи ...', flush=True)
    while True:
        try:
            if not process_one(): time.sleep(3)
        except Exception:
            traceback.print_exc(); time.sleep(10)


if __name__ == '__main__':
    main()
