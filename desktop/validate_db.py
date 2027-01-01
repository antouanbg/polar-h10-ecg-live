#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка на алгоритъма (ecg_live.LiveECG) върху публични бази с разчетени от кардиолози ЕКГ:
MIT-BIH Arrhythmia Database и St Petersburg INCART (PhysioNet, лиценз ODC-By 1.0; не са включени тук) и, като трета
база, извадка от Icentia11k (един канал от носим сензор на гърдите, 250 Hz - най-близкото до Polar H10; лиценз
CC BY-NC-SA 4.0: само за нетърговска употреба, данните не се разпространяват с програмата).

    python3 validate_db.py --download --icentia  # сваля и извадка от Icentia11k (150 пациенти по 1 отрязък, ~320 MB)

    python3 validate_db.py --download            # сваля двете бази от physionet.org (около 0,9 GB) и ги проверява
    python3 validate_db.py --mitdb ПАПКА --incartdb ПАПКА

Как се смята (по правилата на ANSI/AAMI EC57, за да е сравнимо с други програми):
  * сигнал: първият канал при MIT-BIH (MLII при 44 от 48 записа), отвеждане II при INCART; превърнат в
    микроволти и преизчислен на 130 Hz (честотата на Polar H10); подава се на порции, точно както на живо;
  * еталон: етикетите на кардиолозите, групирани в класовете N, S (надкамерни), V (камерни), F, Q;
  * сравнението започва 5 минути след началото на всеки запис; удар съвпада, ако е до 150 ms от еталонния;
  * четирите записа с пейсмейкър (102, 104, 107, 217) са извън статистиката.
Резултат: за всяка база - намерени удари, и за камерните (V) и надкамерните (S) - чувствителност
(каква част от истинските е хваната) и точност (каква част от отбелязаните са истински).
Четците на форматите (.hea, 212, 16, .atr) са написани тук, без външни библиотеки освен numpy.
"""
import argparse, json, os, sys, time, urllib.request
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ecg_live import LiveECG, HZ

TOL = 0.150; START_S = 300.0
PACED = {'102', '104', '107', '217'}
CODES = {1: 'N', 2: 'L', 3: 'R', 4: 'a', 5: 'V', 6: 'F', 7: 'J', 8: 'A', 9: 'S', 10: 'E', 11: 'j', 12: '/', 13: 'Q',
         34: 'e', 35: 'n', 38: 'f', 41: 'r'}
AAMI = dict([(c, 'N') for c in 'NLRej'] + [(c, 'S') for c in 'AaJSn'] + [(c, 'V') for c in 'VEr'] + [('F', 'F')] + [(c, 'Q') for c in '/fQ'])
BASE = 'https://physionet.org/files/%s/1.0.0/'
ICENTIA = 'https://physionet.org/files/icentia11k-continuous-ecg/1.0/'
ICENTIA_STEP = 73                                           # всеки 73-ти пациент от 11 000 -> около 150 пациенти


def icentia_records(n_patients=150, segments=(0,)):
    """Извадката: равномерно през пациентите. Четните по ред са за настройка, нечетните - само за изпит."""
    ids = list(range(0, 11000, ICENTIA_STEP))[:n_patients]
    return [('p%05d_s%02d' % (pid, sg), pid, 'train' if k % 2 == 0 else 'test') for k, pid in enumerate(ids) for sg in segments]


def download_icentia(dest, n_patients=150, segments=(0,)):
    os.makedirs(dest, exist_ok=True); recs = icentia_records(n_patients, segments); ok = 0
    for i, (r, pid, part) in enumerate(recs):
        url = ICENTIA + 'p%02d/p%05d/%s' % (pid // 1000, pid, r)
        try:
            for e in ('.hea', '.atr', '.dat'):
                pth = os.path.join(dest, r + e)
                if os.path.exists(pth) and os.path.getsize(pth) > 0: continue
                sys.stdout.write('\r  свалям Icentia11k: %s%s (%d от %d)      ' % (r, e, i + 1, len(recs))); sys.stdout.flush()
                for attempt in range(3):                     # при прекъсване на мрежата: до три опита
                    try: data = _fetch(url + e, 300); break
                    except Exception:
                        if attempt == 2: raise
                        time.sleep(5)
                open(pth + '.part', 'wb').write(data); os.replace(pth + '.part', pth)
            ok += 1
        except Exception as ex:                             # някои пациенти нямат този отрязък: пропускаме го
            print('\n  %s: не се свали (%s)' % (r, ex))
    print('\n  Icentia11k: налични %d от %d отрязъка' % (ok, len(recs)))
    json.dump({r: part for r, pid, part in recs}, open(os.path.join(dest, 'SPLIT.json'), 'w'))
    return recs


def read_header(path):
    lines = [l for l in open(path).read().splitlines() if l and not l.startswith('#')]
    p = lines[0].split(); nsig = int(p[1]); fs = float(p[2].split('/')[0]); sigs = []
    for l in lines[1:1 + nsig]:
        q = l.split(); gain = q[2].split('/')[0]; base = 0.0
        if '(' in gain: gain, base = gain.split('('); base = float(base.rstrip(')'))
        elif len(q) > 4: base = float(q[4])
        sigs.append(dict(file=q[0], fmt=q[1].split('x')[0].split(':')[0].split('+')[0], gain=float(gain) or 200.0, base=base, name=q[-1]))
    return dict(nsig=nsig, fs=fs, sigs=sigs)


def read_signal(db, rec, lead=None):
    h = read_header(os.path.join(db, rec + '.hea')); raw = np.fromfile(os.path.join(db, h['sigs'][0]['file']), dtype=np.uint8)
    fmt = h['sigs'][0]['fmt']; n = h['nsig']
    if fmt == '212':
        b = raw[:len(raw) // 3 * 3].reshape(-1, 3).astype(np.int32)
        s1 = b[:, 0] | ((b[:, 1] & 0x0F) << 8); s2 = (b[:, 1] >> 4) | (b[:, 2] << 4)
        s1[s1 > 2047] -= 4096; s2[s2 > 2047] -= 4096
        x = np.empty(len(b) * 2, dtype=np.int32); x[0::2] = s1; x[1::2] = s2
    elif fmt == '16':
        x = np.frombuffer(raw[:len(raw) // 2 * 2].tobytes(), dtype='<i2').astype(np.int32)
    else:
        raise ValueError('непознат формат ' + fmt)
    x = x[:len(x) // n * n].reshape(-1, n)
    k = 0
    if lead:
        for i, s in enumerate(h['sigs']):
            if s['name'].upper() == lead.upper(): k = i
    s = h['sigs'][k]
    return (x[:, k] - s['base']) / s['gain'] * 1000.0, h['fs'], s['name']     # микроволти


def read_atr(path):
    b = np.fromfile(path, dtype=np.uint8); t = 0; out = []; i = 0
    while i + 1 < len(b):
        w = int(b[i]) | (int(b[i + 1]) << 8); i += 2; code = w >> 10; d = w & 0x3FF
        if code == 0 and d == 0: break
        if code == 59:                                   # SKIP: следващите 4 байта са дълъг интервал
            v = (int(b[i + 1]) << 24 | int(b[i]) << 16 | int(b[i + 3]) << 8 | int(b[i + 2])); i += 4
            t += v - (1 << 32) if v >= (1 << 31) else v      # интервалът е число със знак
        elif code in (60, 61, 62): pass                  # NUM, SUB, CHN
        elif code == 63: i += d + (d & 1)                # AUX: текст
        else:
            t += d; out.append((t, CODES.get(code)))
    return [(s, c) for s, c in out if c]


def resample(x, fs_in, fs_out):
    n_out = int(round(len(x) * fs_out / fs_in))
    return np.interp(np.arange(n_out) / fs_out, np.arange(len(x)) / fs_in, x)


def run_record(db, rec, lead=None, kind=None):
    x, fs, name = read_signal(db, rec, lead)
    if kind == 'icentia':
        # Заглавните файлове на Icentia не дават сигурна мярка в микроволти, а програмата има прагове в микроволти:
        # сигналът се мащабира така, че типичният удар да е около 1 mV (както при колана).
        d = x - np.median(x); k = int(fs * 2); tops = [np.max(np.abs(d[i:i + k])) for i in range(0, len(d) - k, k)]
        typ = float(np.median(tops)) if tops else 0.0
        if typ > 0: x = d * (1000.0 / typ)
    ann = read_atr(os.path.join(db, rec + '.atr'))
    rt = np.array([s / fs for s, c in ann]); rc = np.array([AAMI[c] for s, c in ann])
    y = resample(x, fs, HZ); dur = len(y) / HZ
    L = LiveECG(); t = 0.0
    for i in range(0, len(y), 73):
        ch = y[i:i + 73]; t += len(ch) / HZ; L.feed(ch, t)
    dt_ = np.array([b[0] for b in L.beats]); dl = np.array([b[2] for b in L.beats])
    keep_r = rt >= START_S; rt, rc = rt[keep_r], rc[keep_r]
    keep_d = dt_ >= START_S - TOL; dt_, dl = dt_[keep_d], dl[keep_d]
    # съпоставяне: всеки еталонен удар с най-близкия намерен до 150 ms (един към един)
    used = np.zeros(len(dt_), bool); m = np.full(len(rt), -1)
    j = 0
    for i, tr in enumerate(rt):
        while j < len(dt_) and dt_[j] < tr - TOL: j += 1
        best = -1; k = j
        while k < len(dt_) and dt_[k] <= tr + TOL:
            if not used[k] and (best < 0 or abs(dt_[k] - tr) < abs(dt_[best] - tr)): best = k
            k += 1
        if best >= 0: used[best] = True; m[i] = best
    r = dict(rec=rec, lead=name, ref=len(rt), det=int((dt_ >= START_S).sum()), tp_qrs=int((m >= 0).sum()))
    r['fp_qrs'] = int((~used & (dt_ >= START_S)).sum())
    for cls, our in (('V', 'W'), ('S', 'S')):
        ref_c = rc == cls
        tp = int(sum(1 for i in np.nonzero(ref_c)[0] if m[i] >= 0 and dl[m[i]] == our))
        det_c = int(((dl == our) & (dt_ >= START_S)).sum())
        if kind == 'icentia':                                # удари, оставени от разчитащите като "некласируеми" (Q), не се броят за грешка
            qd = set(int(m[i]) for i in np.nonzero(rc == 'Q')[0] if m[i] >= 0)
            det_c -= sum(1 for k2 in qd if dl[k2] == our and dt_[k2] >= START_S)
        r[cls] = dict(ref=int(ref_c.sum()), tp=tp, det=det_c)
    # какво става с истинските V, които не са хванати като W
    r['V_as'] = {}
    for i in np.nonzero(rc == 'V')[0]:
        k = 'пропуснат удар' if m[i] < 0 else dl[m[i]]
        r['V_as'][k] = r['V_as'].get(k, 0) + 1
    r['burden_ref'] = round(100.0 * (rc == 'V').sum() / max(1, len(rc)), 2)
    nd = int(((dl != 'X') & (dt_ >= START_S)).sum())
    r['burden_our'] = round(100.0 * r['V']['det'] / max(1, nd), 2)
    return r


def summarize(rows):
    s = dict(records=len(rows))
    tp = sum(r['tp_qrs'] for r in rows); ref = sum(r['ref'] for r in rows); fp = sum(r['fp_qrs'] for r in rows)
    s['qrs_sens'] = round(100.0 * tp / max(1, ref), 2); s['qrs_ppv'] = round(100.0 * tp / max(1, tp + fp), 2)
    for c in ('V', 'S'):
        tpc = sum(r[c]['tp'] for r in rows); refc = sum(r[c]['ref'] for r in rows); detc = sum(r[c]['det'] for r in rows)
        s[c] = dict(ref=refc, det=detc, tp=tpc, sens=round(100.0 * tpc / refc, 1) if refc else None, ppv=round(100.0 * tpc / detc, 1) if detc else None)
    d = [abs(r['burden_our'] - r['burden_ref']) for r in rows]
    s['burden_abs_err_median'] = round(float(np.median(d)), 2); s['burden_abs_err_max'] = round(float(np.max(d)), 2)
    return s


def _fetch(url, timeout=120):
    """Сваля адрес. Python от python.org на Mac често няма списък с доверени сертификати; тогава се ползва
    този от библиотеката certifi (проверката на сертификата остава включена)."""
    import ssl
    try:
        return urllib.request.urlopen(url, timeout=timeout).read()
    except Exception as e:
        if 'CERTIFICATE_VERIFY_FAILED' not in str(e): raise
        try:
            import certifi
        except ImportError:
            raise SystemExit('Липсват доверени сертификати за Python. Пусни: python3 -m pip install certifi  (или "Install Certificates.command" от папката на Python в Applications) и опитай пак.')
        return urllib.request.urlopen(url, timeout=timeout, context=ssl.create_default_context(cafile=certifi.where())).read()


def download(db, dest, exts):
    os.makedirs(dest, exist_ok=True)
    recs = _fetch(BASE % db + 'RECORDS', 60).decode().split()
    for i, r in enumerate(recs):
        for e in exts:
            p = os.path.join(dest, r + e)
            if os.path.exists(p) and os.path.getsize(p) > 0: continue
            sys.stdout.write('\r  свалям %s: %s%s (%d от %d)      ' % (db, r, e, i + 1, len(recs))); sys.stdout.flush()
            open(p + '.part', 'wb').write(_fetch(BASE % db + r + e)); os.replace(p + '.part', p)
    print(); return recs


def download_rhythm(data, cpsc_mb=300):
    """Бази за ритмите: VFDB (камерна тахикардия и мъждене; цялата, ~35 MB) и извадка от CPSC 2021 (предсърдно
    мъждене; до cpsc_mb MB, записи през равни стъпки). Тук само се свалят; проверката и обучението са отделно."""
    download('vfdb', os.path.join(data, 'vfdb'), ('.hea', '.atr', '.dat'))
    dest = os.path.join(data, 'cpsc2021'); os.makedirs(dest, exist_ok=True)
    try: recs = _fetch(BASE % 'cpsc2021' + 'RECORDS', 60).decode().split()
    except Exception as ex:
        print('  CPSC 2021: списъкът със записи не се свали (%s)' % ex); return
    step = max(1, len(recs) // 400); pick = recs[::step]; total = 0; ok = 0
    for i, r in enumerate(pick):
        if total > cpsc_mb * 1e6: break
        try:
            for e in ('.hea', '.atr', '.dat'):
                pth = os.path.join(dest, r + e); os.makedirs(os.path.dirname(pth), exist_ok=True)
                if not (os.path.exists(pth) and os.path.getsize(pth) > 0):
                    sys.stdout.write('\r  свалям CPSC 2021: %s%s (%d от %d, %d MB)      ' % (r, e, i + 1, len(pick), total // 1000000)); sys.stdout.flush()
                    data_ = None
                    for attempt in range(3):
                        try: data_ = _fetch(BASE % 'cpsc2021' + r + e); break
                        except Exception:
                            if attempt == 2: raise
                            time.sleep(3)
                    open(pth + '.part', 'wb').write(data_); os.replace(pth + '.part', pth)
                total += os.path.getsize(pth)
            ok += 1
        except Exception as ex:
            print('\n  %s: не се свали (%s)' % (r, ex))
    print('\n  CPSC 2021: свалени %d записа, %d MB' % (ok, total // 1000000))


MORE_BASES = (('edb', 'European ST-T: 90 записа по 2 ч, 250 Hz, с разчетени удари', 0.5),
              ('sddb', 'Sudden Cardiac Death Holter: 23 записа по около 24 ч, 250 Hz (разчетени удари има при част от тях)', 1.5),
              ('ltafdb', 'Long-Term AF: 84 записа по 24 ч, 128 Hz, с разчетени удари и ритми', 2.8),
              ('ltstdb', 'Long-Term ST: 86 записа по 21-24 ч, 250 Hz, с разчетени удари', 5.5),
              ('butqdb', 'BUT QDB: 18 записа по 24+ ч от носим уред, 1000 Hz, с оценка на качеството на сигнала (без разчетени удари)', 3.5),
              ('cudb', 'CU Ventricular Tachyarrhythmia: 35 къси записа с камерно трептене и мъждене, 250 Hz (за детектора на ритми)', 0.01),
              ('noise-holter-database', 'Noise Holter Database: 6255 къси отрязъка от холтери на 258 души, с разчетени удари и оценка на шума', 0.1),
              ('qtdb', 'QT Database: 105 откъса по 15 мин с ръчно отбелязани начало и край на P, QRS и T - за проверка на мерения QT', 0.1),
              ('afdb', 'MIT-BIH Atrial Fibrillation: 25 записа по 10 ч, 250 Hz, с отбелязани ритми (за детектора на предсърдно мъждене)', 0.7),
              ('stdb', 'MIT-BIH ST Change: 28 записа при натоварване, 360 Hz, с разчетени удари', 0.05))


def _from_zip(db, dest):
    """Цялата база като един архив от PhysioNet. Връща True, ако е станало; иначе се минава на сваляне файл по файл."""
    import io, zipfile
    mark = os.path.join(dest, 'ZIP_DONE')
    if os.path.exists(mark): print('  %s: вече е свалена' % db); return True
    try:
        z = zipfile.ZipFile(io.BytesIO(_fetch('https://physionet.org/static/published-projects/%s/%s-1.0.0.zip' % (db, db), 900))); n = 0
        for name in z.namelist():
            if name.endswith('/') or '..' in name: continue
            rel = name.split('/', 1)[1] if '/' in name else name          # без горната папка на архива
            pth = os.path.join(dest, rel); os.makedirs(os.path.dirname(pth), exist_ok=True)
            open(pth, 'wb').write(z.read(name)); n += 1
        open(mark, 'w').write(str(n)); print('  %s: %d файла от архива' % (db, n)); return True
    except Exception as ex:
        print('  %s: архивът не се свали (%s) - свалям файл по файл' % (db, ex)); return False


def download_more_bases(data, names=None):
    """Трета порция бази с разчетени удари (за модел, който да не зависи от Icentia11k). Големините са приблизителни.
    Вече сваленото се прескача, така че може да се пуска повторно; липсващ вид файл (404) се прескача."""
    for db, what, gb in MORE_BASES:
        if names and db not in names: continue
        print('%s - %s (около %.1f GB)' % (db, what, gb))
        dest = os.path.join(data, db); os.makedirs(dest, exist_ok=True)
        try: recs = _fetch(BASE % db + 'RECORDS', 60).decode().split()
        except Exception as ex:
            print('  %s: списъкът не се свали (%s)' % (db, ex)); continue
        ok = 0; total = 0
        if db == 'noise-holter-database' and _from_zip(db, dest): continue      # хиляди малки файлове: по-бързо е с един архив
        if db == 'butqdb':                                  # записите са в подпапки: 100001/100001_ECG; взима се само ЕКГ и оценките
            recs = [r for r in recs if r.endswith('_ECG')]
        for i, r in enumerate(recs):
            got = False
            for e in (('.hea', '.dat', '@ANN') if db == 'butqdb' else ('.hea', '.atr', '.dat') if db == 'noise-holter-database' else ('.hea', '.atr', '.q1c', '.pu', '.dat') if db == 'qtdb' else ('.hea', '.atr', '.qrs', '.dat') if db == 'afdb' else ('.hea', '.atr', '.ari', '.dat')):
                if e == '@ANN': r, e = r[:-4] + '_ANN', '.csv'
                pth = os.path.join(dest, r + e); os.makedirs(os.path.dirname(pth), exist_ok=True)
                if os.path.exists(pth) and os.path.getsize(pth) > 0: total += os.path.getsize(pth); got = True; continue
                sys.stdout.write('\r  свалям %s: %s%s (%d от %d, %.2f GB)      ' % (db, r, e, i + 1, len(recs), total / 1e9)); sys.stdout.flush()
                for attempt in range(3):
                    try:
                        blob = _fetch(BASE % db + r + e, 900)       # първо се сваля, после се пише - при липсващ файл не остава празен
                        open(pth + '.part', 'wb').write(blob); os.replace(pth + '.part', pth)
                        total += os.path.getsize(pth); got = True; break
                    except Exception as ex:
                        if '404' in str(ex): break
                        if attempt == 2: print('\n  %s%s: не се свали (%s)' % (r, e, ex))
                        else: time.sleep(3)
            ok += got
        print('\n  %s: %d записа, %.2f GB' % (db, ok, total / 1e9))


def download_beat_bases(data):
    """Още бази за ударите: ltdb (дълги записи с много камерни), svdb (надкамерни), nsrdb (здрави - за лъжливите тревоги),
    nstdb (истински шум за наслагване). Общо около 0,9 GB. Липсващ файл се прескача."""
    for db in ('svdb', 'nstdb', 'ltdb', 'nsrdb'):
        dest = os.path.join(data, db); os.makedirs(dest, exist_ok=True)
        try: recs = _fetch(BASE % db + 'RECORDS', 60).decode().split()
        except Exception as ex:
            print('  %s: списъкът не се свали (%s)' % (db, ex)); continue
        ok = 0
        for i, r in enumerate(recs):
            for e in ('.hea', '.atr', '.dat'):
                pth = os.path.join(dest, r + e)
                if os.path.exists(pth) and os.path.getsize(pth) > 0: continue
                sys.stdout.write('\r  свалям %s: %s%s (%d от %d)      ' % (db, r, e, i + 1, len(recs))); sys.stdout.flush()
                for attempt in range(3):
                    try:
                        open(pth + '.part', 'wb').write(_fetch(BASE % db + r + e, 600)); os.replace(pth + '.part', pth); break
                    except Exception as ex:
                        if '404' in str(ex): break                    # някои записи нямат всички видове файлове
                        if attempt == 2: print('\n  %s%s: не се свали (%s)' % (r, e, ex))
                        else: time.sleep(3)
            ok += 1
        print('\n  %s: %d записа' % (db, ok))


def run_db(path, kind, lead=None, records=None):
    recs = records or sorted(f[:-4] for f in os.listdir(path) if f.endswith('.atr') and os.path.exists(os.path.join(path, f[:-4] + '.hea')))
    rows = []
    for r in recs:
        if kind == 'mitdb' and r in PACED: continue
        t0 = time.time()
        try: row = run_record(path, r, lead, kind)
        except Exception as e:
            print('  %s: пропуснат (%s)' % (r, e)); continue
        rows.append(row)
        print('  %s %-4s удари %5d/%5d  V: %4d истински, хванати %4d, отбелязани %4d   товар еталон %5.2f%% наш %5.2f%%   (%.0f сек)'
              % (r, row['lead'], row['tp_qrs'], row['ref'], row['V']['ref'], row['V']['tp'], row['V']['det'], row['burden_ref'], row['burden_our'], time.time() - t0))
    return rows


def main():
    ap = argparse.ArgumentParser(description='Проверка на ecg_live върху MIT-BIH и INCART.')
    ap.add_argument('--mitdb'); ap.add_argument('--incartdb'); ap.add_argument('--download', action='store_true')
    ap.add_argument('--icentiadb', help='папка с извадка от Icentia11k'); ap.add_argument('--icentia', action='store_true', help='с --download: свали и извадка от Icentia11k')
    ap.add_argument('--only-icentia', action='store_true', help='само Icentia11k (другите две бази вече са проверени)')
    ap.add_argument('--data', default=os.path.expanduser('~/.polar-h10-validation'), help='къде да се пазят свалените бази')
    ap.add_argument('--rhythm-bases', action='store_true', help='само свали VFDB и извадка от CPSC 2021 (за камерно и предсърдно мъждене)')
    ap.add_argument('--beat-bases', action='store_true', help='само свали ltdb, svdb, nsrdb и nstdb (още бази за ударите, ~0,9 GB)')
    ap.add_argument('--more-bases', nargs='*', metavar='БАЗА', help='само свали още бази: edb sddb ltafdb ltstdb butqdb cudb noise-holter-database qtdb afdb stdb (без имена - всичките, около 15 GB)')
    ap.add_argument('--out', default=os.path.join(HERE, 'VALIDATION_results.json'))
    a = ap.parse_args()
    if a.more_bases is not None:
        download_more_bases(a.data, a.more_bases or None); print('Базите са в', a.data); return 0
    if a.beat_bases:
        download_beat_bases(a.data); print('Готово. Базите са в', a.data); return 0
    if a.rhythm_bases:
        download_rhythm(a.data); print('Готово. Базите са в', a.data); return 0
    if a.download:
        a.mitdb = os.path.join(a.data, 'mitdb'); a.incartdb = os.path.join(a.data, 'incartdb')
        if not a.only_icentia:
            download('mitdb', a.mitdb, ('.hea', '.atr', '.dat')); download('incartdb', a.incartdb, ('.hea', '.atr', '.dat'))
        if a.icentia or a.only_icentia:
            a.icentiadb = os.path.join(a.data, 'icentia11k'); download_icentia(a.icentiadb)
    res = {}
    if a.only_icentia:
        a.mitdb = a.incartdb = None
        try: res = json.load(open(a.out, encoding='utf-8'))      # пази вече сметнатите две бази
        except Exception: res = {}
    for kind, path, lead, title in (('mitdb', a.mitdb, None, 'MIT-BIH Arrhythmia'), ('incartdb', a.incartdb, 'II', 'INCART'), ('icentia', a.icentiadb, None, 'Icentia11k (извадка)')):
        if not path: continue
        print(title); rows = run_db(path, kind, lead)
        if not rows: continue
        s = summarize(rows); res[kind] = dict(summary=s, records=rows)
        if kind == 'icentia':
            try: split = json.load(open(os.path.join(path, 'SPLIT.json')))
            except Exception: split = {}
            for part, name in (('train', 'за настройка'), ('test', 'за изпит')):
                sub = [r for r in rows if split.get(r['rec']) == part]
                if sub:
                    q = summarize(sub); res[kind]['summary_' + part] = q
                    print('  Icentia11k, %s (%d записа): камерни чувствителност %s%%, точност %s%% (%d истински)' % (name, q['records'], q['V']['sens'], q['V']['ppv'], q['V']['ref']))
        print('  ОБЩО %s: записи %d; намерени удари %.2f%% (точност %.2f%%); камерни: чувствителност %s%%, точност %s%% (%d истински); надкамерни: %s%% / %s%%'
              % (title, s['records'], s['qrs_sens'], s['qrs_ppv'], s['V']['sens'], s['V']['ppv'], s['V']['ref'], s['S']['sens'], s['S']['ppv']))
    if res:
        json.dump(res, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('Резултатите са записани в', a.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
