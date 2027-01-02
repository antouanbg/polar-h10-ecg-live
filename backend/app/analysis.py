"""Смятане на един запис със същия двигател като приложението и програмата за компютър (desktop/ecg_live.py).
Входът е ZIP от [ ЗАПИСИ ] или самият файл PolarH10_ecg_*.csv. Прекъсванията на връзката (скок над 0,5 сек в часа
на пробите) се подават на двигателя като прекъсвания, както в справките досега."""
import csv, datetime as dt, hashlib, io, os, sys, zipfile
from .config import settings

GAP_S = 0.5
CHUNK = 73
_engine = None


def engine():
    global _engine
    if _engine is None:
        d = os.path.abspath(settings.engine_dir)
        if not os.path.exists(os.path.join(d, 'ecg_live.py')): raise RuntimeError('няма ecg_live.py в ' + d)
        if d not in sys.path: sys.path.insert(0, d)
        import ecg_live
        h = hashlib.sha256()
        for name in ('ecg_live.py', 'pvc_model.json', 'rhythm_model.json'):
            p = os.path.join(d, name)
            if os.path.exists(p): h.update(open(p, 'rb').read())
        _engine = (ecg_live, h.hexdigest()[:16])
    return _engine


def _epoch(s):
    """'2027-01-01 21:30:44.123' -> секунди от 1970 (местно време на записа, както го пише приложението)."""
    return dt.datetime(int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]), int(s[17:19])).timestamp() + (float('0' + s[19:]) if len(s) > 19 else 0.0)


def _open_parts(path):
    """Връща (поток с ЕКГ, поток с акселерометър или None, име)."""
    if zipfile.is_zipfile(path):
        z = zipfile.ZipFile(path); names = z.namelist()
        ecg = sorted(n for n in names if os.path.basename(n).startswith('PolarH10_ecg_') and n.endswith('.csv'))
        if not ecg: raise ValueError('в архива няма файл PolarH10_ecg_*.csv')
        acc = ecg[0].replace('_ecg_', '_acc_')
        fa = io.TextIOWrapper(z.open(acc), encoding='utf-8', newline='') if acc in names else None
        return io.TextIOWrapper(z.open(ecg[0]), encoding='utf-8', newline=''), fa, os.path.basename(ecg[0])
    acc = path.replace('_ecg_', '_acc_')
    return open(path, encoding='utf-8', newline=''), (open(acc, encoding='utf-8', newline='') if acc != path and os.path.exists(acc) else None), os.path.basename(path)


def analyse(path):
    E, ver = engine()
    fe, fa, name = _open_parts(path)
    L = E.LiveECG(); events = []
    L.on_event = lambda t, k, d: events.append((t, k, d))
    acc_rows = 0
    if fa is not None:
        for r in csv.reader(fa):
            if not r or r[0].startswith('time') or len(r) < 5 or not r[4]: continue
            try: L.set_motion(_epoch(r[0]), float(r[4])); acc_rows += 1
            except Exception: continue
        fa.close()
    buf = []; prev = None; first = None; last = None; gaps = 0; n = 0
    for r in csv.reader(fe):
        if not r or r[0].startswith('time'): continue
        try: t = _epoch(r[0]); v = float(r[1])
        except Exception: continue
        if first is None: first = t
        if prev is not None and abs(t - prev) > GAP_S:
            if buf: L.feed(buf, prev); buf = []
            L.gap(); gaps += 1
        buf.append(v); prev = last = t; n += 1
        if len(buf) >= CHUNK: L.feed(buf, t); buf = []
    if buf: L.feed(buf, prev)
    fe.close()
    if n == 0: raise ValueError('файлът няма ЕКГ проби')
    beats = L.beats; ts = [dt.datetime.fromtimestamp(b[0]) for b in beats]
    rows, nums = E.holter_table(ts, [b[1] for b in beats], [b[2] for b in beats], L.rec_ms / 1000.0, (L.ront, L.cpl_n) if L.cpl_n else None)
    valid = L.valid(); hours = {}
    for b in beats:
        k = dt.datetime.fromtimestamp(b[0]).strftime('%Y-%m-%d %H'); h = hours.setdefault(k, [0, 0, 0])
        if b[2] == 'X': h[2] += 1
        else:
            h[0] += 1
            if b[2] == 'W': h[1] += 1
    alarm = [dict(time=dt.datetime.fromtimestamp(t).isoformat(timespec='seconds'), kind=k, detail=d) for t, k, d in events if k in E.ALARM_KINDS]
    iso = lambda t: dt.datetime.fromtimestamp(t).isoformat(timespec='seconds')
    return dict(
        engine=ver, file=name, start=iso(first), end=iso(last), samples=n, gaps=gaps, has_acc=acc_rows > 0,
        recorded_min=round(L.rec_ms / 60000.0, 1), noise_min=round(L.noise_ms / 60000.0, 1),
        beats=int(valid), weak=int(L.total['W']), supraventricular=int(L.total['S']), unclear=int(L.total['X']),
        burden_pct=round(100.0 * L.total['W'] / valid, 2) if valid else None, bigeminy_pct=round(L.pct_bigeminy(), 2),
        events={k: int(v) for k, v in L.events.items() if v}, alarms=alarm,
        pairs_same_shape=int(getattr(L, 'pair_same', 0)), pairs_first_differs=int(getattr(L, 'pair_diff', 0)),
        qt=(dict(qt=L.iv['qt'], qtc_bazett=L.iv['qtc_bazett'], qtc_fridericia=L.iv['qtc_fridericia']) if L.iv else None),
        qt_margin=(dict(mean_ms=round(L.cpl_sum / L.cpl_n), min_ms=round(L.cpl_min), in_vulnerable_zone=int(L.ront), of=int(L.cpl_n)) if L.cpl_n else None),
        coupling=(L.coupling() if hasattr(L, 'coupling') else None),
        holter=[[a, b] for a, b in rows],
        hours=[dict(hour=k, beats=v[0], weak=v[1], burden_pct=round(100.0 * v[1] / v[0], 2) if v[0] else None, unclear=v[2]) for k, v in sorted(hours.items())],
        notes=([] if acc_rows else ['няма данни от акселерометъра: без поза и движение']),
        disclaimer='Ориентир от едно отвеждане. Не е медицинско изделие и не е диагноза. Тревогите не са проверени от човек.')
