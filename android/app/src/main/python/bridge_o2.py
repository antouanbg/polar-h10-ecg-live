# Трети източник: пръстен за кислород Wellue/Viatom O2Ring по Bluetooth LE. Отделен от ЕКГ сензорите:
# собствени файлове O2Ring_*.csv и собствени сметки (кислород, пулс, спадове). НЕ брои удари и НЕ е мерило
# за бигеминия - "преполовеният" пулс е само ориентир.
#
# Протокол (прочетен от проекта viatom-ble, лиценз MIT, github.com/ecostech/viatom-ble): на услугата
# 14839ac4-7d7e-415c-9a42-167340cf2339 се пише заявката aa 17 e8 00 00 00 00 1b; отговорът идва като известие:
# байт 7 кислород %, 8 пулс, 14 батерия %, 16 движение, 17 перфузия (x0,1 %), 18 дали е на пръста.
# Връзката и стойностите на живо са потвърдени на истински пръстен на 02.01.2027.
import csv, datetime as dt, json, os, time

VERSION = '0.17.0'
REQUEST_HEX = 'aa17e8000000001b'
PERIOD = 2.0               # сек между две заявки (прави ги Kotlin)
SILENT = 15.0              # сек без отговор -> "няма данни от пръстена"
LOW = 90                   # под това е "нисък кислород"
LOW_SEC = 10.0             # ... поне толкова секунди, за да се запише събитие
DROP_WIN = 120.0           # спад: спрямо най-високата стойност в предходните 2 мин
DROP_MIN = 12.0            # ... с продължителност поне 12 сек (същият метод като в докладите от файловете на пръстена)
HALF_PULSE = 48            # пулс под това: ориентир за бигеминия (правило на пациента от 28.12.2026)
STEP = 10.0                # стъпка на графиката, сек
S = {}


def _ts(epoch):
    return dt.datetime.fromtimestamp(epoch).strftime('%Y-%m-%d %H:%M:%S')


def start(out_dir, record):
    stop(); S.clear(); now = time.time()
    S.update(t0=now, events=[], files=[], record=bool(record), last=None, cur=None, n=0, sum=0, min=None, lt90=0.0, lt48=0, pulse_sum=0,
             win=[], drop={3: None, 4: None}, drops={3: 0, 4: 0}, low_t=None, low_on=False, off=False, gone=False, worn_sec=0.0,
             series=[], pseries=[], sb=None, battery=-1, err='', ck='ask', ib=b'', clock_diff=None)
    if record:
        stamp = dt.datetime.fromtimestamp(now).strftime('%Y%m%d_%H%M%S')
        day = os.path.join(out_dir, dt.datetime.fromtimestamp(now).strftime('%Y-%m-%d')); os.makedirs(day, exist_ok=True)
        for key, name, header in (('f', 'o2', ['time', 'spo2_pct', 'pulse_bpm', 'motion', 'pi_pct', 'battery_pct', 'worn']), ('f_ev', 'events', ['time', 'event', 'detail'])):
            p = os.path.join(day, 'O2Ring_%s_%s.csv' % (name, stamp)); f = open(p, 'w', newline='', encoding='utf-8'); w = csv.writer(f); w.writerow(header)
            S[key] = (f, w); S['files'].append(p)
    _event(now, 'начало на записа', '')
    return json.dumps(S['files'])


def stop():
    for key in ('f', 'f_ev'):
        if key in S:
            try: S[key][0].close()
            except Exception: pass
            S.pop(key, None)


def files():
    for key in ('f', 'f_ev'):
        if key in S:
            try: S[key][0].flush()
            except Exception: pass
    return json.dumps(S.get('files', []))


def _event(t, kind, detail=''):
    S['events'].append((t, kind, detail)); del S['events'][:-400]
    if 'f_ev' in S:
        S['f_ev'][1].writerow([_ts(t), kind, detail]); S['f_ev'][0].flush()


def note(kind, detail=''):
    if 't0' in S:
        _event(time.time(), kind, detail)
        if kind == 'O2Ring' and detail.startswith('свързан'): S['ck'] = 'ask'     # при всяко свързване: проверка на часовника


def reconnect():
    """Нова връзка с пръстена: прозорецът за спадове започва наново, сборовете остават."""
    if 't0' in S: S['win'] = []; S['drop'] = {3: None, 4: None}; S['low_t'] = None


# ---------- часовникът на пръстена ----------
# При всяко свързване се пита пръстенът за настройките му (команда 0x14, отговор JSON с CurTIME и CurBAT).
# Ако часовникът му се разминава с телефона с повече от CLOCK_TOL секунди, се сверява (команда 0x16, SetTIME)
# и се пита пак за потвърждение. Нашите файлове винаги са по часовника на телефона; часовникът на пръстена
# важи за записите, които той пази сам (ViHealth). Пакет: AA, команда, ~команда, блок (2), дължина (2), данни, CRC-8.
CLOCK_TOL = 30
TIME_FORMAT = '%Y-%m-%d,%H:%M:%S'


def _crc8(bs):
    c = 0
    for b in bs:
        c ^= b
        for _ in range(8): c = ((c << 1) ^ 7) & 255 if c & 128 else (c << 1) & 255
    return c


def _pkt(cmd, data=b''):
    head = bytes([0xAA, cmd, cmd ^ 0xFF, 0, 0, len(data) & 255, len(data) >> 8]) + data
    return (head + bytes([_crc8(head)])).hex()


def request():
    """Какво да се прати на пръстена сега: обикновено искане за показанията; при свързване - проверка на часовника."""
    st = S.get('ck'); now = time.time()
    if st in ('wait', 'wait2'):                              # до следващото искане не е дошъл цял отговор
        S['ck'] = 'done'; _event(now, 'часовникът на пръстена не е проверен', 'няма отговор')
    elif st in ('ask', 'ask2'):
        S['ck'] = 'wait' if st == 'ask' else 'wait2'; S['ib'] = b''
        return _pkt(0x14)
    elif st == 'set':
        S['ck'] = 'ask2'
        return _pkt(0x16, ('{"SetTIME":"%s"}' % dt.datetime.fromtimestamp(now).strftime(TIME_FORMAT)).encode('ascii'))
    return REQUEST_HEX


def _info(payload, t, st):
    try:
        cfg = json.loads(payload.decode('ascii', 'ignore').rstrip(' \t\r\n\0'))
        diff = int(round(dt.datetime.strptime(cfg['CurTIME'], TIME_FORMAT).timestamp() - t))
    except Exception:
        S['ck'] = 'done'; _event(t, 'часовникът на пръстена не е проверен', 'неразбран отговор'); return
    S['clock_diff'] = diff
    try:
        b = int(str(cfg.get('CurBAT', '')).strip('% '))
        if 0 <= b <= 100: S['battery'] = b
    except Exception: pass
    if abs(diff) <= CLOCK_TOL:
        S['ck'] = 'done'
        if st == 'wait2': _event(t, 'часовникът на пръстена е сверен', 'остава %+d сек' % diff)
        elif not S.get('ck_ok'): S['ck_ok'] = True; _event(t, 'часовникът на пръстена е верен', '%+d сек спрямо телефона' % diff)
    elif st == 'wait':
        S['ck'] = 'set'; _event(t, 'часовникът на пръстена се разминава', '%+d сек спрямо телефона - сверявам го' % diff)
    else:
        S['ck'] = 'done'; _event(t, 'часовникът на пръстена не се свери', 'още %+d сек - свери го от ViHealth' % diff)


def events_all():
    return json.dumps([[dt.datetime.fromtimestamp(t).strftime('%H:%M:%S'), k, d] for t, k, d in S.get('events', [])][::-1], ensure_ascii=False)


def parse(data):
    """Едно известие -> (кислород, пулс, батерия, движение, перфузия %, на пръста) или None, ако пакетът е къс."""
    if data is None or len(data) < 19: return None
    return data[7], data[8], data[14], data[16], data[17] / 10.0, data[18] != 0


def feed_packet(hexdata, t):
    if 't0' not in S: return ''
    st = S.get('ck')
    if st in ('wait', 'wait2'):                              # отговорът с настройките идва на парчета по 20 байта
        try: d = bytes.fromhex(hexdata)
        except Exception: return ''
        if not S['ib'] and (not d or d[0] != 0x55): return ''
        S['ib'] += d
        if len(S['ib']) >= 7:
            want = 8 + S['ib'][5] + (S['ib'][6] << 8)
            if len(S['ib']) >= want: _info(S['ib'][7:want - 1], t, st)
        return ''
    try: r = parse(bytes.fromhex(hexdata))
    except Exception: r = None
    if r is None: return ''                                 # продължение на пакет или друг отговор
    spo2, pulse, bat, motion, pi, worn = r
    prev = S['last']; S['last'] = t
    if S['gone']: S['gone'] = False; _event(t, 'данните от пръстена се върнаха', '')
    if 0 <= bat <= 100: S['battery'] = bat
    valid = worn and 50 <= spo2 <= 100 and 20 <= pulse <= 250
    if 'f' in S: S['f'][1].writerow([_ts(t), spo2 if valid else '', pulse if valid else '', motion, ('%.1f' % pi) if valid else '', bat, 1 if worn else 0])
    if not worn:
        if not S['off']: S['off'] = True; _event(t, 'пръстенът не е на пръста', '')
        S['cur'] = None; S['win'] = []; S['drop'] = {3: None, 4: None}; S['low_t'] = None; _graph(t, 0); return ''
    if S['off']: S['off'] = False; _event(t, 'пръстенът е на пръста', '')
    if not valid:
        S['cur'] = dict(spo2=None, pulse=None, motion=motion, pi=pi, calib=True); _graph(t, 0); return ''   # още мери (нули)
    dtm = min(t - prev, 2 * PERIOD + 1) if prev is not None else PERIOD
    S['cur'] = dict(spo2=spo2, pulse=pulse, motion=motion, pi=pi, calib=False)
    S['n'] += 1; S['sum'] += spo2; S['pulse_sum'] += pulse; S['worn_sec'] += dtm
    if S['min'] is None or spo2 < S['min']: S['min'] = spo2
    if spo2 < LOW: S['lt90'] += dtm
    if pulse < HALF_PULSE: S['lt48'] += 1
    # нисък кислород: събитие след LOW_SEC поред
    if spo2 < LOW:
        if S['low_t'] is None: S['low_t'] = t; S['low_min'] = spo2
        S['low_min'] = min(S['low_min'], spo2)
        if not S['low_on'] and t - S['low_t'] >= LOW_SEC:
            S['low_on'] = True; _event(t, 'нисък кислород', 'под %d%% от %d сек (сега %d%%, пулс %d, движение %d)' % (LOW, t - S['low_t'], spo2, pulse, motion))
    else:
        if S['low_on']: _event(t, 'кислородът се върна', 'над %d%%; най-ниско %d%%, общо %d сек' % (LOW, S['low_min'], t - S['low_t']))
        S['low_t'] = None; S['low_on'] = False
    # спадове с 3% и 4%
    w = S['win']; w.append((t, spo2))
    while w and t - w[0][0] > DROP_WIN: w.pop(0)
    base = max(v for _, v in w)
    for th in (3, 4):
        if base - spo2 >= th:
            if S['drop'][th] is None: S['drop'][th] = [t, False]
            d = S['drop'][th]
            if not d[1] and t - d[0] + dtm >= DROP_MIN: d[1] = True; S['drops'][th] += 1     # + една стъпка: 3 поредни отчета през 4 сек са 12 сек, както във файловете
        else: S['drop'][th] = None
    _graph(t, spo2, pulse)
    return ''


def _graph(t, spo2, pulse=0):
    """За всеки STEP секунди: най-ниският кислород и средният пулс (0 = няма стойност)."""
    b = S['sb']
    if b is None: S['sb'] = b = [t, 0, 0, 0]
    while t - b[0] >= STEP:
        S['series'].append(b[1]); S['pseries'].append(int(round(b[2] / float(b[3]))) if b[3] else 0); S['sb'] = b = [b[0] + STEP, 0, 0, 0]
        if len(S['series']) > 6000: del S['series'][:1000]; del S['pseries'][:1000]
    if spo2 and (b[1] == 0 or spo2 < b[1]): b[1] = spo2
    if pulse: b[2] += pulse; b[3] += 1


def state():
    if 't0' not in S: return json.dumps({'ready': False})
    now = time.time(); last = S['last']
    age = now - (last if last is not None else S['t0']); missing = age > (SILENT if last is not None else 30.0)
    if missing and not S['gone']:
        S['gone'] = True; _event(now, 'няма данни от пръстена', 'от %d сек%s' % (age, '' if last is not None else ' (от началото)'))
    warn = ''
    if S['gone']:
        a = int(age); warn = 'НЯМА ДАННИ ОТ ' + ('%d СЕК' % a if a < 120 else '%d МИН' % (a // 60) if a < 7200 else '%d Ч %02d МИН' % (a // 3600, a % 3600 // 60))
    c = None if S['gone'] else S['cur']; n = S['n']; hours = S['worn_sec'] / 3600.0
    try: size = os.path.getsize(S['files'][0]) if S.get('files') else 0
    except Exception: size = 0
    ev = [[dt.datetime.fromtimestamp(t).strftime('%H:%M'), k, d] for t, k, d in S['events'][-6:]][::-1]
    out = dict(ready=True, source='o2', version=VERSION, record=S['record'], bytes=size, elapsed=int(now - S['t0']),
               spo2=(c or {}).get('spo2'), pulse=(c or {}).get('pulse'), motion=(c or {}).get('motion'), pi=(c or {}).get('pi'),
               calibrating=bool(c and c.get('calib')), worn=not S['off'], battery=S['battery'], clock_diff=S.get('clock_diff'), clock_state=S.get('ck'),
               mean=(round(S['sum'] / n, 1) if n else None), min=S['min'], sec_lt90=int(S['lt90']), worn_min=int(S['worn_sec'] / 60),
               odi4=(round(S['drops'][4] / hours, 1) if hours >= 0.25 else None), odi3=(round(S['drops'][3] / hours, 1) if hours >= 0.25 else None),
               drops4=S['drops'][4], drops3=S['drops'][3], pulse_mean=(int(round(S['pulse_sum'] / n)) if n else None),
               half_pulse_pct=(round(100.0 * S['lt48'] / n, 1) if n else None), low_now=bool(S['low_on']),
               series=S['series'], pulse_series=S['pseries'], step=int(STEP), events=ev, streams_warn=warn, err=S['err'])
    return json.dumps(out, ensure_ascii=False)


# ---------- история: всички записи от пръстена, пазени в телефона ----------
_hist_cache = {}


def _summarize(path, points=360):
    """Един файл O2Ring_o2_*.csv -> същите показатели като на живо (същият метод за спадовете) + крива за графиката."""
    ts = []; sp = []; pu = []
    with open(path, encoding='utf-8', newline='') as f:
        for r in csv.reader(f):
            if not r or r[0] == 'time' or len(r) < 7 or r[6] != '1' or not r[1] or not r[2]: continue
            try: t = dt.datetime.strptime(r[0], '%Y-%m-%d %H:%M:%S').timestamp(); s = int(r[1]); p = int(r[2])
            except Exception: continue
            ts.append(t); sp.append(s); pu.append(p)
    n = len(ts)
    if n < 5: return None
    worn = 0.0; lt90 = 0.0; drops = {3: 0, 4: 0}; cur = {3: None, 4: None}; win = []; prev = None
    depth = {'3': 0, '4': 0, '5-6': 0, '7-9': 0, '10+': 0}; deep = [None]            # спадове по дълбочина (най-дълбоката точка на всеки спад)
    def close():
        d = deep[0]; deep[0] = None
        if d is None: return
        depth['3' if d < 4 else '4' if d < 5 else '5-6' if d < 7 else '7-9' if d < 10 else '10+'] += 1
    for t, s in zip(ts, sp):
        dtm = min(t - prev, 2 * PERIOD + 1) if prev is not None else PERIOD
        if prev is not None and t - prev > 60: win = []; cur = {3: None, 4: None}; close()  # прекъсване: нов прозорец
        prev = t; worn += dtm
        if s < LOW: lt90 += dtm
        win.append((t, s))
        while win and t - win[0][0] > DROP_WIN: win.pop(0)
        base = max(v for _, v in win)
        for th in (3, 4):
            if base - s >= th:
                if cur[th] is None: cur[th] = [t, False]
                if not cur[th][1] and t - cur[th][0] + dtm >= DROP_MIN: cur[th][1] = True; drops[th] += 1
                if th == 3 and cur[th][1]: cur[th].append(base - s); deep[0] = max(cur[th][2:])
            else:
                if th == 3: close()
                cur[th] = None
    close()
    hours = worn / 3600.0; step = max(STEP, (ts[-1] - ts[0]) / float(points)); series = []; pser = []; b0 = ts[0]; low = 0; ps = 0; pn = 0
    for t, s, p in zip(ts, sp, pu):
        while t - b0 >= step: series.append(low); pser.append(int(round(ps / float(pn))) if pn else 0); b0 += step; low = 0; ps = 0; pn = 0
        if low == 0 or s < low: low = s
        ps += p; pn += 1
    series.append(low); pser.append(int(round(ps / float(pn))) if pn else 0)
    return dict(start=_ts(ts[0]), end=_ts(ts[-1]), worn_min=int(worn / 60), mean=round(sum(sp) / float(n), 1), min=min(sp), sec_lt90=int(lt90),
                odi4=(round(drops[4] / hours, 1) if hours >= 0.25 else None), odi3=(round(drops[3] / hours, 1) if hours >= 0.25 else None),
                drops4=drops[4], drops3=drops[3], depth=depth, pulse_mean=int(round(sum(pu) / float(n))), half_pulse_pct=round(100.0 * sum(1 for p in pu if p < HALF_PULSE) / n, 1),
                series=series, pulse_series=pser, pulse_min=min(pu), pulse_max=max(pu), step=int(round(step)))


def history(out_dir):
    """Всички записи от пръстена в паметта на телефона, най-новите първи. Готовите файлове се смятат веднъж."""
    live = S['files'][0] if S.get('files') else None
    if live and 'f' in S:
        try: S['f'][0].flush()
        except Exception: pass
    out = []
    for root, _, names in os.walk(out_dir):
        for name in names:
            if not (name.startswith('O2Ring_o2_') and name.endswith('.csv')): continue
            p = os.path.join(root, name)
            try: size = os.path.getsize(p)
            except Exception: continue
            c = _hist_cache.get(p)
            if c is None or c[0] != size or p == live:
                try: c = (size, _summarize(p))
                except Exception: c = (size, None)
                _hist_cache[p] = c
            if c[1]: out.append(dict(c[1], file=name, live=(p == live)))
    out.sort(key=lambda x: x['start'], reverse=True)
    return json.dumps(out, ensure_ascii=False)
