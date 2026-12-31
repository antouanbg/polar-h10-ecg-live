#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сваля две бази, които не са в PhysioNet във вид "запис + разчитане", и ги записва във формата на
останалите бази (WFDB: .hea + .dat + .atr), за да се четат от validate_db.py и от обучението.

1) VitalDB Arrhythmia Database - ЕКГ по време на операция (отвеждане II, 500 Hz) от 482 души, с разчетени
   удари N / S / V / U, проверени от анестезиолози. Разчитанията са в github.com/vitaldb/arrdb, самият
   сигнал се тегли от api.vitaldb.net по номера на случая. Взима се само разчетеният отрязък.
   Лиценз: CC BY 4.0 (и разчитанията, и сигналите от VitalDB).
2) CPSC 2020 (с ключ --cpsc2020) - 10 записа по около 24 ч от носим уред с едно отвеждане, 400 Hz;
   отбелязани са само камерните (V) и надкамерните (S) удари, нормалните не са. Лиценз не е обявен -
   годна е за проверка и проучване; дали може да влиза в продукт, трябва да се уточни.

Пускане:  python3 vitaldb_download.py            (всички случаи от VitalDB)
          python3 vitaldb_download.py --cases 5  (проба с първите 5)
          python3 vitaldb_download.py --cpsc2020 (само CPSC 2020)
Ако прекъсне, се пуска пак и продължава оттам, докъдето е стигнал.
"""
import argparse, csv, gzip, io, os, subprocess, sys, time, urllib.request, zipfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

API = 'https://api.vitaldb.net'
ANN_ZIP = 'https://github.com/vitaldb/arrdb/archive/refs/heads/main.zip'
TRACK = 'SNUADC/ECG_II'
CPSC_ZIP = 'https://opensz.oss-cn-beijing.aliyuncs.com/ICBEB2020/file/TrainingSet.zip'
PAD_S = 10.0                                                # толкова секунди сигнал преди първия и след последния разчетен удар
CODE = {'N': 1, 'V': 5, 'S': 9, 'U': 13}                    # кодове на WFDB: N, V, S и Q (неясен)


def _fetch(url, timeout=300):
    """Сваля адрес; при липсващи доверени сертификати на Python ползва тези от certifi (проверката остава)."""
    import ssl
    req = urllib.request.Request(url, headers={'User-Agent': 'polar-h10-ecg-live'})
    try:
        return urllib.request.urlopen(req, timeout=timeout).read()
    except Exception as e:
        if 'CERTIFICATE_VERIFY_FAILED' not in str(e): raise
        import certifi
        return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context(cafile=certifi.where())).read()


def _fetch_file(url, path, what):
    """Голям файл на парчета, с показване докъде е стигнал."""
    import ssl
    req = urllib.request.Request(url, headers={'User-Agent': 'polar-h10-ecg-live'})
    try:
        r = urllib.request.urlopen(req, timeout=120)
    except Exception as e:
        if 'CERTIFICATE_VERIFY_FAILED' not in str(e): raise
        import certifi
        r = urllib.request.urlopen(req, timeout=120, context=ssl.create_default_context(cafile=certifi.where()))
    total = int(r.headers.get('Content-Length') or 0); got = 0
    with open(path + '.part', 'wb') as f:
        while True:
            b = r.read(1 << 20)
            if not b: break
            f.write(b); got += len(b)
            sys.stdout.write('\r  свалям %s: %.2f GB%s      ' % (what, got / 1e9, ' от %.2f' % (total / 1e9) if total else '')); sys.stdout.flush()
    print()
    if total and got != total: raise IOError('свалянето прекъсна (%d от %d байта)' % (got, total))
    os.replace(path + '.part', path)


def _gunzip(blob):
    return gzip.decompress(blob) if blob[:2] == b'\x1f\x8b' else blob


# ---------------------------------------------------------------- запис във формата на другите бази

def write_wfdb(folder, rec, x_uv, fs, beats, lead, note):
    """x_uv - сигнал в микроволти; beats - [(номер на отчет, буква)]. Файлът .atr се пише последен: има ли го, записът е цял."""
    x = np.asarray(x_uv, dtype=np.float64)
    bad = ~np.isfinite(x)
    if bad.any():                                           # липсващи отчети: държи се последната известна стойност
        idx = np.where(~bad, np.arange(len(x)), 0); np.maximum.accumulate(idx, out=idx); x = x[idx]
        x[~np.isfinite(x)] = 0.0
    q = np.clip(np.rint(x), -32767, 32767).astype('<i2')
    q.tofile(os.path.join(folder, rec + '.dat'))
    with open(os.path.join(folder, rec + '.hea'), 'w') as f:
        f.write('%s 1 %g %d\n%s.dat 16 1000 16 0 %d 0 0 %s\n# %s\n' % (rec, fs, len(q), rec, int(q[0]) if len(q) else 0, lead, note))
    out = bytearray(); t = 0
    for s, c in sorted(beats):
        d = int(s) - t
        if d < 0: continue
        if d > 1023:                                        # дълъг интервал: SKIP и 4 байта (първо старшата дума)
            out += (59 << 10).to_bytes(2, 'little') + (d >> 16).to_bytes(2, 'little') + (d & 0xFFFF).to_bytes(2, 'little'); d = 0
        out += ((CODE[c] << 10) | d).to_bytes(2, 'little'); t = int(s)
    out += b'\x00\x00'
    with open(os.path.join(folder, rec + '.atr.part'), 'wb') as f: f.write(out)
    os.replace(os.path.join(folder, rec + '.atr.part'), os.path.join(folder, rec + '.atr'))


def align_score(x, fs, samples):
    """Дял на разчетените удари, при които около отбелязаното място наистина има остър зъбец
    (размахът в +-60 ms е поне 2 пъти по-голям от този 200-320 ms по-късно). Нисък дял = разместено време."""
    a = int(0.06 * fs); b1 = int(0.20 * fs); b2 = int(0.32 * fs); ok = n = 0
    for s in samples[:: max(1, len(samples) // 400)]:
        if s - a < 0 or s + b2 >= len(x): continue
        w = x[s - a:s + a + 1]; r = x[s + b1:s + b2]
        if not (np.isfinite(w).all() and np.isfinite(r).all()): continue
        n += 1; ok += (w.max() - w.min()) > 2.0 * (r.max() - r.min())
    return round(100.0 * ok / n, 1) if n else None


# ---------------------------------------------------------------- VitalDB

def get_annotations(dest):
    """Разчитанията (482 файла + metadata.csv) от хранилището на авторите, на един път."""
    ann = os.path.join(dest, 'annotations')
    if os.path.exists(os.path.join(ann, 'metadata.csv')): return ann
    os.makedirs(ann, exist_ok=True)
    print('  свалям разчитанията от github.com/vitaldb/arrdb ...')
    z = zipfile.ZipFile(io.BytesIO(_fetch(ANN_ZIP, 600))); n = 0
    for name in z.namelist():
        base = os.path.basename(name)
        if base.startswith('Annotation_file_') and base.endswith('.csv'):
            open(os.path.join(ann, base), 'wb').write(z.read(name)); n += 1
    meta = [m for m in z.namelist() if os.path.basename(m) == 'metadata.csv']
    if not meta or not n: raise SystemExit('В архива няма разчитания - хранилището е променено.')
    open(os.path.join(ann, 'metadata.csv'), 'wb').write(z.read(meta[0]))            # последен: има ли го, всичко е разархивирано
    print('  разчитания: %d файла' % n)
    return ann


def read_annotation(path):
    """[(секунда от началото на записа, буква, лошо качество)] - само редовете с удар."""
    out = []
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        b = (r.get('beat_type') or '').strip().upper()
        if b not in CODE: continue                          # празни редове (начало/край на лош участък), P и др.
        try: t = float(r['time_second'])
        except (TypeError, ValueError): continue
        out.append((t, b, (r.get('bad_signal_quality') or '').strip().lower() == 'true'))
    return out


def track_ids(dest):
    """Номер на случая -> идентификатор на пистата с отвеждане II."""
    p = os.path.join(dest, 'trks_ecg2.csv')
    if not os.path.exists(p):
        print('  свалям списъка с писти от api.vitaldb.net ...')
        rows = csv.DictReader(io.StringIO(_gunzip(_fetch(API + '/trks', 600)).decode('utf-8', 'replace')))
        with open(p + '.part', 'w') as f:
            for r in rows:
                if r.get('tname') == TRACK: f.write('%s,%s\n' % (r['caseid'], r['tid']))
        os.replace(p + '.part', p)
    return dict(l.strip().split(',') for l in open(p) if ',' in l)


def parse_track(blob):
    """Писта с вълна: колона време (попълнена само в началото и в края) и колона стойности в mV.
    Връща (стойности, честота, време на първия отчет)."""
    lines = _gunzip(blob).decode('ascii', 'replace').split('\n')
    lines = [l for l in lines[1:] if l]                     # без заглавния ред
    v = np.empty(len(lines), dtype=np.float32); times = []
    for i, l in enumerate(lines):
        a, _, b = l.partition(',')
        try: v[i] = float(b)
        except ValueError: v[i] = np.nan                    # '-nan(ind)' или празно
        if a:
            try:
                t = float(a)
                if t == t: times.append((i, t))
            except ValueError: pass
    if len(v) < 2 or not times: raise ValueError('празна писта')
    t0 = times[0][1] if times[0][0] == 0 else 0.0
    last_i, last_t = times[-1]
    fs = last_i / (last_t - t0) if last_i > 0 and last_t > t0 else 0.0
    if len(times) > 2 and times[1][0] == 1 and times[1][1] > t0:       # вторият ред носи стъпката между отчетите
        fs2 = 1.0 / (times[1][1] - t0)
        if not fs or abs(fs2 - fs) / fs2 < 0.02: fs = fs2
    if not 100.0 <= fs <= 2000.0: raise ValueError('неочаквана честота %.1f Hz' % fs)
    return v, float(round(fs)) if abs(fs - round(fs)) < 0.5 else fs, t0


_lib = {'tried': False, 'mod': None}

def ecg_by_library(caseid):
    """Резервен път, ако адресът за отделна писта не работи: библиотеката на VitalDB (тегли целия случай)."""
    if not _lib['tried']:
        _lib['tried'] = True
        try:
            import vitaldb
        except ImportError:
            print('\n  адресът за писти не отговаря - инсталирам библиотеката vitaldb (еднократно) ...')
            subprocess.call([sys.executable, '-m', 'pip', 'install', '-q', 'vitaldb'])
            try: import vitaldb
            except ImportError: vitaldb = None
        _lib['mod'] = vitaldb
    if _lib['mod'] is None: raise IOError('няма достъп до сигнала')
    v = _lib['mod'].load_case(int(caseid), [TRACK], 1 / 500)
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    if len(v) < 2: raise ValueError('празна писта')
    return v, 500.0, 0.0


def download_vitaldb(data, cases=None):
    dest = os.path.join(data, 'vitaldb'); os.makedirs(dest, exist_ok=True)
    print('VitalDB Arrhythmia: ЕКГ по време на операция, отвеждане II, 500 Hz, с разчетени удари')
    ann = get_annotations(dest)
    ids = sorted((int(r['case_id']) for r in csv.DictReader(open(os.path.join(ann, 'metadata.csv'), encoding='utf-8-sig')) if (r.get('case_id') or '').strip().isdigit()))
    if cases: ids = ids[:cases]
    try: tids = track_ids(dest)
    except Exception as e:
        print('  списъкът с писти не се свали (%s) - минавам на резервния път' % e); tids = {}
    index = os.path.join(dest, 'INDEX.csv')
    if not os.path.exists(index): open(index, 'w').write('record,case,fs,seconds,beats,V,S,U,bad_quality_beats,missing_pct,aligned_pct\n')
    done = fail = 0; traffic = 0; t_start = time.time(); tot = dict(N=0, V=0, S=0, U=0)
    for k, cid in enumerate(ids):
        rec = 'v%04d' % cid
        if os.path.exists(os.path.join(dest, rec + '.atr')): done += 1; continue
        beats = read_annotation(os.path.join(ann, 'Annotation_file_%d.csv' % cid)) if os.path.exists(os.path.join(ann, 'Annotation_file_%d.csv' % cid)) else []
        if not beats: fail += 1; print('\n  случай %d: няма разчитане' % cid); continue
        sys.stdout.write('\r  случай %d (%d от %d), свалени %.2f GB, готови %d, пропуснати %d      ' % (cid, k + 1, len(ids), traffic / 1e9, done, fail)); sys.stdout.flush()
        try:
            v = None
            if str(cid) in tids:
                for attempt in range(3):
                    try:
                        blob = _fetch('%s/%s' % (API, tids[str(cid)]), 900); traffic += len(blob); v, fs, t0 = parse_track(blob); break
                    except ValueError: raise
                    except Exception:
                        if attempt == 2: break
                        time.sleep(5 * (attempt + 1))
            if v is None: v, fs, t0 = ecg_by_library(cid)
            a = max(0, int((beats[0][0] - PAD_S - t0) * fs)); b = min(len(v), int((beats[-1][0] + PAD_S - t0) * fs) + 1)
            if b - a < fs * 5: raise ValueError('разчетеният отрязък е извън сигнала')
            x = v[a:b].astype(np.float64) * 1000.0           # mV -> микроволти
            sm = [(int(round((t - t0) * fs)) - a, c, q) for t, c, q in beats]
            sm = [(s, c, q) for s, c, q in sm if 0 <= s < len(x)]
            miss = 100.0 * float(np.mean(~np.isfinite(x))); al = align_score(x, fs, [s for s, _, _ in sm])
            with open(os.path.join(dest, rec + '.quality.csv'), 'w') as f:          # кои удари са в участък с лошо качество
                f.write('sample,beat,bad_quality\n'); f.writelines('%d,%s,%d\n' % (s, c, q) for s, c, q in sm)
            write_wfdb(dest, rec, x, fs, [(s, c) for s, c, _ in sm], 'II', 'VitalDB case %d, lead II, samples %d-%d of the track; beat labels: VitalDB Arrhythmia Database (CC BY 4.0)' % (cid, a, b))
            n = dict((c, sum(1 for _, cc, _ in sm if cc == c)) for c in 'NVSU')
            for c in n: tot[c] += n[c]
            open(index, 'a').write('%s,%d,%g,%.0f,%d,%d,%d,%d,%d,%.2f,%s\n' % (rec, cid, fs, len(x) / fs, len(sm), n['V'], n['S'], n['U'], sum(q for _, _, q in sm), miss, '' if al is None else al))
            done += 1
        except Exception as e:
            fail += 1; print('\n  случай %d пропуснат: %s' % (cid, e))
    print('\n  VitalDB: готови %d от %d случая, пропуснати %d, за %.0f мин. Нови удари в това пускане: N %d, V %d, S %d, неясни %d.'
          % (done, len(ids), fail, (time.time() - t_start) / 60, tot['N'], tot['V'], tot['S'], tot['U']))
    print('  Опис по случаи: %s (колоната aligned_pct показва дали времето на разчитането съвпада със сигнала)' % index)
    return done


# ---------------------------------------------------------------- CPSC 2020

def download_cpsc2020(data):
    dest = os.path.join(data, 'cpsc2020'); os.makedirs(dest, exist_ok=True)
    print('CPSC 2020: 10 записа по ~24 ч от носим уред, едно отвеждане, 400 Hz; отбелязани само V и S удари')
    try:
        from scipy.io import loadmat
    except ImportError:
        raise SystemExit('Липсва scipy (чете файловете .mat). Пусни: python3 -m pip install scipy')
    zp = os.path.join(dest, 'TrainingSet.zip')
    if not os.path.exists(zp): _fetch_file(CPSC_ZIP, zp, 'CPSC 2020')
    z = zipfile.ZipFile(zp); names = z.namelist(); made = 0
    index = os.path.join(dest, 'INDEX.csv'); rows = []
    for i in range(1, 11):
        rec = 'A%02d' % i
        if os.path.exists(os.path.join(dest, rec + '.atr')): made += 1; continue
        dn = [n for n in names if os.path.basename(n) == rec + '.mat']; rn = [n for n in names if os.path.basename(n) == 'R%02d.mat' % i]
        if not dn or not rn: print('  %s: липсва в архива' % rec); continue
        sys.stdout.write('\r  обработвам %s (%d от 10)      ' % (rec, i)); sys.stdout.flush()
        x = np.asarray(loadmat(io.BytesIO(z.read(dn[0])))['ecg'], dtype=np.float64).reshape(-1)
        ref = loadmat(io.BytesIO(z.read(rn[0])))['ref']
        S = np.asarray(ref['S_ref'][0, 0]).reshape(-1).astype(np.int64); V = np.asarray(ref['V_ref'][0, 0]).reshape(-1).astype(np.int64)
        V = np.unique(V); S = np.setdiff1d(np.unique(S), V)
        scale = 1000.0 if np.nanpercentile(np.abs(x[:: max(1, len(x) // 200000)]), 99.9) < 30.0 else 1.0     # mV или вече микроволти
        beats = [(int(s), 'V') for s in V if 0 <= s < len(x)] + [(int(s), 'S') for s in S if 0 <= s < len(x)]
        write_wfdb(dest, rec, x * scale, 400, beats, 'ECG', 'CPSC 2020 %s; only V and S beats are annotated, all other beats are unlabelled; scale x%g' % (rec, scale))
        rows.append('%s,400,%.2f,%d,%d,%s\n' % (rec, len(x) / 400 / 3600, len(V), len(S), align_score(x, 400, sorted(int(s) for s in V) or sorted(int(s) for s in S))))
        made += 1
    if rows:
        new = not os.path.exists(index)
        with open(index, 'a') as f:
            if new: f.write('record,fs,hours,V,S,aligned_pct\n')
            f.writelines(rows)
    print('\n  CPSC 2020: готови %d от 10 записа в %s' % (made, dest))
    return made


def main():
    ap = argparse.ArgumentParser(description='Сваля VitalDB Arrhythmia (и по желание CPSC 2020) във формата на другите бази.')
    ap.add_argument('--data', default=os.path.expanduser('~/.polar-h10-validation'), help='къде да се пазят базите')
    ap.add_argument('--cases', type=int, default=0, help='само първите толкова случая от VitalDB (за проба)')
    ap.add_argument('--cpsc2020', action='store_true', help='само CPSC 2020')
    ap.add_argument('--both', action='store_true', help='VitalDB и след това CPSC 2020')
    a = ap.parse_args()
    if not a.cpsc2020: download_vitaldb(a.data, a.cases or None)
    if a.cpsc2020 or a.both:
        try: download_cpsc2020(a.data)
        except Exception as e: print('  CPSC 2020 не се свали: %s' % e)
    print('Базите са в', a.data)
    return 0


if __name__ == '__main__':
    sys.exit(main())
