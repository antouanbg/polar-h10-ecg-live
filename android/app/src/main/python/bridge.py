# Мост между приложението за Android (Kotlin) и ecg_live.py - същите сметки като на компютъра.
# Kotlin подава пробите от колана; оттук се връща състоянието за екрана като JSON и се пишат същите CSV файлове.
import csv, datetime as dt, json, math, os, statistics, time
import ecg_live as E

VERSION = '0.17.0'
HZ = E.HZ
PREFIX = 'PolarH10'                 # начало на името на файловете; второто копие на моста (bridge_ms) го сменя на Movesense
S = {}


def _ts(epoch):
    return dt.datetime.fromtimestamp(epoch).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]


def _open(path, header):
    f = open(path, 'w', newline='', encoding='utf-8'); w = csv.writer(f); w.writerow(header); return f, w


def start(out_dir, record):
    """Нов запис. out_dir - папка за файловете; record - дали да се пишат файлове."""
    stop()
    S.clear()
    S.update(events=[], t0=time.time(), samples=0, rr_ok=[], rr_prev=None, calm=[], irreg=False, pulse=None,
             acc=[], acc_t=None, move=0.0, pose='', files=[], record=bool(record), gaps=0, err='', hr=[], hw=[], hb=None,
             pend=[], strips=[], strips_n=0, gap_t=None)
    S['live'] = E.LiveECG(on_event=_event)
    if record:
        stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
        day = os.path.join(out_dir, 'записи', dt.datetime.now().strftime('%Y-%m-%d')); os.makedirs(day, exist_ok=True)
        for key, name, header in (('f_ecg', 'ecg', ['time', 'ecg_uV']), ('f_beat', 'beats', ['time', 'rr_ms', 'beat', 'similarity', 'coupling_ms']),
                                  ('f_ev', 'events', ['time', 'event', 'detail']), ('f_acc', 'acc', ['time', 'x_mg', 'y_mg', 'z_mg', 'move_sd_mg', 'pose'])):
            p = os.path.join(day, '%s_%s_%s.csv' % (PREFIX, name, stamp)); S[key] = _open(p, header); S['files'].append(p)
        p = os.path.join(day, '%s_strips_%s.jsonl' % (PREFIX, stamp)); S['f_strip'] = open(p, 'w', encoding='utf-8'); S['files'].append(p)   # лентите около тревогите
    _event(time.time(), 'начало на записа', '')
    return json.dumps(S['files'])


def stop():
    for key in ('f_ecg', 'f_beat', 'f_ev', 'f_acc'):
        if key in S:
            try: S[key][0].close()
            except Exception: pass
            S.pop(key, None)
    if 'f_strip' in S:
        try: S['f_strip'].close()
        except Exception: pass
        S.pop('f_strip', None)


def files():
    for key in ('f_ecg', 'f_beat', 'f_ev', 'f_acc'):
        if key in S:
            try: S[key][0].flush()
            except Exception: pass
    return json.dumps(S.get('files', []))


def _event(t, kind, detail=''):
    S['events'].append((t, kind, detail)); del S['events'][:-400]
    if 'f_ev' in S:
        S['f_ev'][1].writerow([_ts(t), kind, detail]); S['f_ev'][0].flush()
    if kind in E.ALARM_KINDS or kind == MARK: S['pend'].append([t, kind, detail, False])         # лентата се прави след 6 сек, за да има и какво следва
    elif kind == 'поправка':                                 # програмата сама е отменила последната тревога
        for q in S['pend'][-1:]: q[3] = True
        if not S['pend'] and S['strips'] and t - S['strips'][-1]['epoch'] < 20: S['strips'][-1]['withdrawn'] = True; S['strips_n'] += 1


STRIP_BEFORE = 6.0; STRIP_AFTER = 6.0
MARK = 'отбелязано от мен'          # бутонът "Усещам нещо": лента с 14 сек преди и 6 сек след (колкото пази буферът)
MARK_BEFORE = 14.0


def _make_strips(t_now):
    """Лента от 12 сек около всяка тревога (6 преди, 6 след), с етикетите на ударите и проверка дали прилича на смущение."""
    L = S['live']
    while S['pend'] and t_now - S['pend'][0][0] >= STRIP_AFTER:
        t, kind, detail, withdrawn = S['pend'].pop(0)
        buf = L.buf; n = len(buf)
        i1 = n - int(round((t_now - (t + STRIP_AFTER)) * HZ)); i0 = i1 - int(round(((MARK_BEFORE if kind == MARK else STRIP_BEFORE) + STRIP_AFTER) * HZ))
        if i1 <= 0 or i1 - max(0, i0) < HZ * 4: continue
        i0 = max(0, i0); x = [int(v) for v in buf[i0:i1]]; t_start = t + STRIP_AFTER - len(x) / HZ
        beats = [[round(b[0] - t_start, 2), b[2]] for b in L.beats[-60:] if t_start <= b[0] <= t + STRIP_AFTER]
        usual = statistics.median(L.amp) if len(L.amp) >= 8 else None
        gp = S.get('gap_t'); had_gap = bool(gp and t_start - 2 <= gp <= t + STRIP_AFTER)
        try: verdict, why = E.strip_check(x, [(o, l) for o, l in beats], t - t_start, usual, L.motion_at(t), had_gap)
        except Exception as ex: verdict, why = 'няма оценка', ['%s: %s' % (type(ex).__name__, ex)]
        rec = dict(epoch=t, t=dt.datetime.fromtimestamp(t).strftime('%H:%M:%S'), date=dt.datetime.fromtimestamp(t).strftime('%Y-%m-%d'), kind=kind, detail=detail,
                   hz=HZ, ev_off=round(t - t_start, 2), ecg=x, beats=beats, verdict=verdict, why=why, withdrawn=bool(withdrawn),
                   pose=S.get('pose', ''), move=round(S.get('move', 0.0), 0))
        S['strips'].append(rec); del S['strips'][:-40]; S['strips_n'] += 1
        if 'f_strip' in S:
            try: S['f_strip'].write(json.dumps(rec, ensure_ascii=False) + '\n'); S['f_strip'].flush()
            except Exception: pass


def strips_n():
    return int(S.get('strips_n', 0))


def strips():
    """Лентите около тревогите, най-новите първи."""
    return json.dumps(S.get('strips', [])[::-1], ensure_ascii=False)


def events_all():
    """Всички събития от записа, най-новите първи - за страницата със събитията."""
    return json.dumps([[dt.datetime.fromtimestamp(t).strftime('%H:%M:%S'), k, d] for t, k, d in S.get('events', [])][::-1], ensure_ascii=False)


HR_STEP = 10.0


def _hr_point(t, rr, lab):
    """Пулс във времето: по една точка на 10 секунди - среден пулс от всички удари в интервала и брой слаби."""
    b = S['hb']
    if b is None or t - b[0] > 1800: S['hb'] = b = [t, 0, 0.0, 0]
    while t - b[0] >= HR_STEP:
        S['hr'].append(int(round(60000.0 * b[1] / b[2])) if (b[1] >= 2 and b[2] > 0) else 0); S['hw'].append(b[3])
        S['hb'] = b = [b[0] + HR_STEP, 0, 0.0, 0]
        if len(S['hr']) > 6000: del S['hr'][:1000]; del S['hw'][:1000]
    if rr and lab != 'X' and 250 < rr < 3000: b[1] += 1; b[2] += rr
    if lab == 'W': b[3] += 1


def note(kind, detail=''):
    """Събитие от приложението (връзка, прекъсване)."""
    if 'live' in S: _event(time.time(), kind, detail)


def gap():
    if 'live' in S:
        S['gap_t'] = time.time(); S['live'].gap(); S['gaps'] += 1; S['t_last'] = None; S['rr_ok'] = []; S['rr_prev'] = None; S['calm'] = []; S['irreg'] = False; S['pulse'] = None


def _pulse_gate(rr):
    """Както на компютъра: при по-ранен удар или дълга пауза не се показва число, докато не минат 3 равни удара."""
    prev, S['rr_prev'] = S['rr_prev'], rr
    if not S['irreg']:
        med = statistics.median(S['rr_ok']) if len(S['rr_ok']) >= 3 else None
        if med and (rr < 0.80 * med or rr > 1.30 * med): S['irreg'] = True; S['calm'] = []
        else:
            S['rr_ok'].append(rr); del S['rr_ok'][:-5]
    else:
        if prev and 0.85 <= rr / prev <= 1.18: S['calm'].append(rr)
        else: S['calm'] = []
        if len(S['calm']) >= 3: S['irreg'] = False; S['rr_ok'] = list(S['calm'])
    if len(S['rr_ok']) >= 2: S['pulse'] = int(round(60000.0 / (sum(S['rr_ok'][-5:]) / len(S['rr_ok'][-5:]))))


def feed(samples, t_last):
    """ЕКГ проби в микроволти; t_last - час (сек от 1970) на последната."""
    if 'live' not in S: return
    x = [int(v) for v in samples]; n = len(x)
    if not n: return
    S['ecg_last'] = time.time()
    # Часът на пристигане на пакета трепти с десетки милисекунди. Пробите са равномерни (130 в секунда), затова
    # времето върви по техния брой и само леко се придърпва към часовника; при прекъсване започва наново.
    prev = S.get('t_last'); exp = None if prev is None else prev + n / HZ
    if exp is None or abs(t_last - exp) > 1.0: t = t_last
    else: t = exp + max(-0.003, min(0.003, 0.02 * (t_last - exp)))
    S['t_last'] = t_last = t
    if 'f_ecg' in S:
        w = S['f_ecg'][1]
        for i, v in enumerate(x): w.writerow([_ts(t_last - (n - 1 - i) / HZ), v])
    S['samples'] += n
    try:
        names = {'N': 'нормален', 'W': 'слаб', 'S': 'ранен с обичайна форма', 'X': 'неясен'}
        for bt, rr, lab, corr in S['live'].feed(x, t_last):
            if 'f_beat' in S:
                ci = dict(S['live'].ci_recent).get(bt) if lab == 'W' else None      # сцепление начало-начало, само за слаб удар след нормален
                S['f_beat'][1].writerow([_ts(bt), int(round(rr)) if rr else '', names[lab], '%.2f' % corr, int(round(ci)) if ci else ''])
            if rr and lab != 'X' and 250 < rr < 3000: _pulse_gate(rr)
            _hr_point(bt, rr, lab)
        if S['pend']: _make_strips(t_last)
    except Exception as ex:                                # сметките никога не бива да спират записа
        S['err'] = '%s: %s' % (type(ex).__name__, ex)


def feed_acc(xs, ys, zs, t_last):
    """Акселерометър в mg (коя да е честота). Веднъж в секунда: движение (разсейване) и груба поза."""
    if 'live' not in S: return
    S['acc_last'] = time.time()
    a = S['acc']
    for x, y, z in zip(xs, ys, zs): a.append((int(x), int(y), int(z)))
    if S['acc_t'] is None: S['acc_t'] = t_last
    if t_last - S['acc_t'] < 1.0 or len(a) < 8: return
    n = len(a); mx = sum(p[0] for p in a) / n; my = sum(p[1] for p in a) / n; mz = sum(p[2] for p in a) / n
    mag = [math.sqrt(p[0] * p[0] + p[1] * p[1] + p[2] * p[2]) for p in a]; mm = sum(mag) / n
    sd = math.sqrt(sum((m - mm) ** 2 for m in mag) / n)
    g = max(1.0, math.sqrt(mx * mx + my * my + mz * mz)); ux, uy, uz = mx / g, my / g, mz / g
    if sd >= 60: pose = 'движение'
    elif abs(ux) > 0.7: pose = 'изправен'
    elif uz > 0.7: pose = 'по гръб'
    elif uz < -0.7: pose = 'по корем'
    elif abs(uy) > 0.7: pose = 'ляв хълбок' if uy > 0 else 'десен хълбок'
    else: pose = 'наклонен'
    S['move'] = sd; S['pose'] = pose; S['live'].set_motion(t_last, sd)
    S['acc'] = []; S['acc_t'] = t_last
    if 'f_acc' in S: S['f_acc'][1].writerow([_ts(t_last), int(round(mx)), int(round(my)), int(round(mz)), '%.1f' % sd, pose])


def set_motion(sd, t_last):
    """Само движение, без поза (за сензор, чието положение върху тялото не е известно)."""
    if 'live' not in S: return
    S['acc_last'] = time.time()
    S['move'] = float(sd); S['pose'] = ''; S['live'].set_motion(t_last, float(sd))
    if 'f_acc' in S: S['f_acc'][1].writerow([_ts(t_last), '', '', '', '%.1f' % sd, ''])


ECG_SILENT = 15.0      # сек без ЕКГ проби -> "няма ЕКГ поток"
ACC_SILENT = 60.0      # сек без данни от акселерометъра -> "няма акселерометър"


def _streams(now):
    """Проверка в реално време дали идват и двата потока от сензора (вика се всяка секунда от state()).
    При изчезване и при връщане се записва събитие; връща текст за екрана (празен, ако всичко идва)."""
    t0 = S['t0']; warn = []
    for key, last, silent, grace, gone, back, what in (
            ('ecg_gone', S.get('ecg_last'), ECG_SILENT, 30.0, 'няма ЕКГ поток', 'ЕКГ потокът се върна', 'ЕКГ'),
            ('acc_gone', S.get('acc_last'), ACC_SILENT, 90.0, 'няма акселерометър', 'акселерометърът се върна', 'акселерометър')):
        age = now - (last if last is not None else t0); missing = age > (silent if last is not None else grace)
        if key == 'acc_gone' and S.get('ecg_gone'): missing = bool(S.get(key))      # без ЕКГ сензорът го няма изобщо: едно съобщение стига
        if missing and not S.get(key):
            S[key] = True
            _event(now, gone, ('от сензора не идват %s данни от %d сек' % (what, age)) + ('' if last is not None else ' (от началото на записа)') +
                   ('; ударите не се броят' if key == 'ecg_gone' else '; няма поза и движение, ЕКГ се записва'))
        elif not missing and S.get(key):
            S[key] = False; _event(now, back, 'данните идват отново')
        if S.get(key): warn.append('НЯМА %s ОТ %s' % (what.upper(), _dur(age)))
    return ' · '.join(warn)


def _dur(sec):
    sec = int(sec)
    return '%d СЕК' % sec if sec < 120 else ('%d МИН' % (sec // 60) if sec < 7200 else '%d Ч %02d МИН' % (sec // 3600, sec % 3600 // 60))


def state():
    """Всичко за екрана, като JSON."""
    if 'live' not in S: return json.dumps({'ready': False})
    L = S['live']; e = L.events; v = L.valid()
    strap, lvl = L.strap_status()
    rhythm = 'събирам образец' if v < 8 else ('лош сигнал' if L.bad_signal else (L.state or ('поредица' if L.wrun >= 3 else 'спокоен')))
    if L.vf_on: rhythm = 'камерно мъждене?'
    elif L.af_on: rhythm = 'предсърдно мъждене?'
    tail = [int(q) for q in L.buf[-int(6 * HZ):]] if len(L.buf) else []
    ev = [[dt.datetime.fromtimestamp(t).strftime('%H:%M'), k, d] for t, k, d in S['events'][-6:]][::-1]
    w5 = L.w5.pct(); w60 = L.w60.pct()
    now = time.time(); warn = _streams(now)                 # липсващ поток: събитие и надпис; позата не се показва като вярна
    no_acc = bool(S.get('acc_gone'))
    try: size = os.path.getsize(S['files'][0]) if S.get('files') else 0
    except Exception: size = 0
    out = dict(ready=True, version=VERSION, bytes=size, elapsed=int(time.time() - S['t0']), samples=S['samples'], record=S['record'],
               pulse=S['pulse'], irregular=bool(S['irreg']), bad_signal=bool(L.bad_signal), rhythm=rhythm,
               burden=round(L.pct_total(), 1), burden5=None if w5 is None else round(w5, 1), burden60=None if w60 is None else round(w60, 1),
               bigeminy=round(L.pct_bigeminy(), 1), weak=int(L.total['W']), beats=int(v), pairs=int(e['двойка']), runs=int(e['камерна поредица']),
               vt=int(e['камерна тахикардия'] + e['продължителна камерна тахикардия']), pauses=int(e['пауза']),
               qtc=(int(L.iv['qtc_fridericia']) if L.iv else None), ront=int(L.ront),
               ront_recent=bool(L.ront_t is not None and L.last_t is not None and L.last_t - L.ront_t < 60),
               qt_margin=(int(round(L.cpl_sum / L.cpl_n)) if L.cpl_n else None), qt_margin_min=(int(round(L.cpl_min)) if L.cpl_n else None), af=bool(L.af_on), vf=bool(L.vf_on),
               strap=strap, strap_level=int(lvl), pose=('няма акселерометър' if no_acc else S['pose']), move=(0 if no_acc else round(S['move'], 0)), acc_ok=not no_acc, ecg_ok=not S.get('ecg_gone'), streams_warn=warn, gaps=S['gaps'], events=ev, ecg=tail, err=S['err'],
               model=bool(E.MODEL), hr=S['hr'], hw=S['hw'], hr_step=int(HR_STEP), coupling=L.coupling())
    return json.dumps(out, ensure_ascii=False)
