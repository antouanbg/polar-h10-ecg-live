# -*- coding: utf-8 -*-
"""История на ЕКГ записите, пазени в телефона: по един ред за запис + подробности по часове и крива за графиката.
Чете готовите файлове *_beats_*.csv и *_events_*.csv (Polar H10 и Movesense); нищо не смята наново по ЕКГ.
Товарът е както в справката: слаби удари от всички разпознати (нормални + слаби + ранни), неясните не се броят."""
import csv, datetime as dt, json, os

VERSION = '0.16.0'
SENSORS = ('PolarH10', 'Movesense')
VALID = ('нормален', 'слаб', 'ранен с обичайна форма')
_cache = {}


def _alarm_kinds():
    try:
        import ecg_live as E
        return tuple(E.ALARM_KINDS)
    except Exception:
        return ()


def _t(s):
    try: return dt.datetime.strptime(s[:19], '%Y-%m-%d %H:%M:%S')
    except Exception: return None


def summarize(path, points=180):
    rows = []
    with open(path, encoding='utf-8', newline='') as f:
        for r in csv.reader(f):
            if len(r) < 3 or r[0] == 'time': continue
            t = _t(r[0])
            if t is None: continue
            try: rr = int(r[1]) if r[1] else 0
            except Exception: rr = 0
            try: ci = int(r[4]) if len(r) > 4 and r[4] else 0
            except Exception: ci = 0
            rows.append((t, rr, r[2], ci))
    v = [x for x in rows if x[2] in VALID]
    if len(v) < 20: return None
    n = len(v); weak = sum(1 for x in v if x[2] == 'слаб'); early = sum(1 for x in v if x[2] == VALID[2])
    rrs = [x[1] for x in v if 250 < x[1] < 3000]
    rec_min = sum(rrs) / 60000.0
    cis = sorted(x[3] for x in v if x[3])
    start = v[0][0]; end = v[-1][0]
    # по часове (както таблицата на холтера)
    hours = {}
    for t, rr, lab, _ in v:
        h = hours.setdefault(t.strftime('%d.%m %H'), [0, 0, 0, 0])
        h[0] += 1; h[1] += lab == 'слаб'
        if 250 < rr < 3000: h[2] += rr; h[3] += 1
    hourly = [dict(h=k + ' Ч', beats=a[0], weak=a[1], pct=round(100.0 * a[1] / a[0], 1), pulse=(int(round(60000.0 * a[3] / a[2])) if a[2] else None)) for k, a in hours.items()]
    # крива: товар % и среден пулс на стъпка
    span = max(1.0, (end - start).total_seconds()); step = max(60.0, span / points); nb = int(span // step) + 1
    b = [[0, 0, 0, 0] for _ in range(nb)]
    for t, rr, lab, _ in v:
        c = b[min(nb - 1, int((t - start).total_seconds() // step))]
        c[0] += 1; c[1] += lab == 'слаб'
        if 250 < rr < 3000: c[2] += rr; c[3] += 1
    series = [(int(round(100.0 * c[1] / c[0])) if c[0] >= 10 else -1) for c in b]
    pser = [(int(round(60000.0 * c[3] / c[2])) if c[2] and c[0] >= 10 else 0) for c in b]
    pp = [p for p in pser if p]
    # събития от същия запис
    alarms = {}; gaps = 0; kinds = _alarm_kinds(); aser = [0] * nb; marks = 0
    ev = path.replace('_beats_', '_events_')
    if os.path.exists(ev):
        with open(ev, encoding='utf-8', newline='') as f:
            for r in csv.reader(f):
                if len(r) < 2 or r[0] == 'time': continue
                if r[1] in kinds or r[1] == 'отбелязано от мен':
                    te = _t(r[0])
                    if te is not None and start <= te <= end: aser[min(nb - 1, int((te - start).total_seconds() // step))] += 1 if r[1] in kinds else 100
                if r[1] == 'отбелязано от мен': marks += 1
                if r[1] in kinds: alarms[r[1]] = alarms.get(r[1], 0) + 1
                elif r[1] in ('прекъсване', 'няма ЕКГ поток', 'връзката прекъсна'): gaps += 1
    return dict(start=start.strftime('%Y-%m-%d %H:%M:%S'), end=end.strftime('%Y-%m-%d %H:%M:%S'), rec_min=int(round(rec_min)),
                beats=n, weak=weak, early=early, unclear=len(rows) - n, burden=round(100.0 * weak / n, 2),
                pulse_mean=(int(round(60000.0 * len(rrs) / sum(rrs))) if rrs else None), pulse_min=(min(pp) if pp else None), pulse_max=(max(pp) if pp else None),
                coupling=(cis[len(cis) // 2] if len(cis) >= 5 else None), coupling_n=len(cis), alarms=alarms, alarms_n=sum(alarms.values()), gaps=gaps,
                hourly=hourly, alarm_series=aser, marks=marks, series=series, pulse_series=pser, step=int(round(step)))


def history(out_dir, live_json='[]'):
    """Всички ЕКГ записи в паметта на телефона, най-новите първи. Готовите файлове се смятат веднъж; текущите винаги наново."""
    try: live = set(json.loads(live_json))
    except Exception: live = set()
    out = []
    for root, _, names in os.walk(out_dir):
        for name in names:
            if not name.endswith('.csv') or '_beats_' not in name or not name.startswith(SENSORS): continue
            p = os.path.join(root, name)
            try: size = os.path.getsize(p)
            except Exception: continue
            c = _cache.get(p)
            if c is None or c[0] != size or p in live:
                try: c = (size, summarize(p))
                except Exception: c = (size, None)
                _cache[p] = c
            if c[1]: out.append(dict(c[1], file=name, sensor=('Movesense' if name.startswith('Movesense') else 'Polar H10'), live=(p in live)))
    out.sort(key=lambda x: x['start'], reverse=True)
    return json.dumps(out, ensure_ascii=False)
