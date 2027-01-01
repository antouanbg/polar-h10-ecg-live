#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Второ мнение върху записан файл с ЕКГ, с утвърдени отворени методи (библиотеката NeuroKit2, лиценз MIT):

  1) броят на ударите по три независими метода - NeuroKit, Pan-Tompkins (1985) и Hamilton (2002) - и колко от
     ударите на нашата програма съвпадат с всеки от тях (+-80 ms);
  2) втора мярка за края на Т-вълната (очертаване с DWT) върху спокойни минути от записа - за сверка на QT.

Тези методи НЕ различават камерен от нормален удар - това второ мнение е за броенето на ударите и за
интервалите, не за товара. Пускане:  python3 second_opinion.py PolarH10_ecg_....csv
Нужно: pip install neurokit2   (останалото идва с него)
"""
import json, os, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HZ = 130
CHUNK = 300 * HZ
TOL = 0.08                                                   # удари на по-малко от 80 ms един от друг се смятат за един и същ
METHODS = (('neurokit', 'NeuroKit'), ('pantompkins1985', 'Pan-Tompkins 1985'), ('hamilton2002', 'Hamilton 2002'))


def load(path):
    """(време в секунди от началото, стойности, граници на непрекъснатите части)."""
    T = []; V = []
    with open(path, encoding='utf-8') as f:
        next(f, None)
        for line in f:
            a, _, b = line.partition(',')
            try: V.append(float(b)); T.append(int(a[11:13]) * 3600 + int(a[14:16]) * 60 + float(a[17:]))
            except ValueError: continue
    T = np.array(T); V = np.array(V)
    d = np.diff(T); T[1:] += 86400 * np.cumsum(d < -43200)       # минава полунощ
    d = np.diff(T); cuts = [0] + [int(i) + 1 for i in np.where(np.abs(d) > 0.5)[0]] + [len(T)]
    return T, V, cuts


def our_beats(T, V, cuts):
    """Ударите на нашата програма (същото броене като на живо, с прекъсванията)."""
    import ecg_live as M
    L = M.LiveECG()
    for a, b in zip(cuts[:-1], cuts[1:]):
        if a: L.gap()
        for i in range(a, b, 73):
            j = min(i + 73, b); L.feed(V[i:j], float(T[j - 1]))
    return np.array([b[0] for b in L.beats]), np.array([b[2] for b in L.beats]), L


def match(a, b, tol=TOL):
    """Колко от a имат съсед в b на разстояние до tol."""
    if not len(a) or not len(b): return 0
    i = np.searchsorted(b, a); i0 = np.clip(i - 1, 0, len(b) - 1); i1 = np.clip(i, 0, len(b) - 1)
    return int(np.sum(np.minimum(np.abs(a - b[i0]), np.abs(a - b[i1])) <= tol))


def classic_pvc(T, V, cuts, peaks_t):
    """Брояч 3: класическо правило за камерен удар върху удари, намерени от независим детектор.
    Удар е камерен, ако е (1) преждевременен - идва на по-малко от 85 % от обичайния интервал, (2) широк - QRS е поне
    1,25 пъти по-широк от обичайния за записа, и (3) след него има пауза - следващият интервал е по-дълъг от обичайния.
    Не ползва нашия модел, нашите образци или нашия детектор. Връща часовете на ударите, които брои за камерни."""
    from scipy.signal import butter, filtfilt
    b_, a_ = butter(2, [5.0 / (HZ / 2.0), 40.0 / (HZ / 2.0)], btype='band')
    out = []; half = int(0.16 * HZ)
    for a, b in zip(cuts[:-1], cuts[1:]):
        if b - a < HZ * 20: continue
        x = filtfilt(b_, a_, V[a:b].astype(float)); ta = T[a:b]
        k = (peaks_t >= ta[0]) & (peaks_t <= ta[-1]); pt = peaks_t[k]
        if len(pt) < 12: continue
        idx = np.clip(np.searchsorted(ta, pt), half, len(x) - half - 1)
        wid = np.empty(len(idx)); amp = np.empty(len(idx))
        for n, i in enumerate(idx):
            seg = np.abs(x[i - half:i + half + 1]); m = seg.max(); amp[n] = m
            on = np.where(seg > 0.3 * m)[0]; wid[n] = (on[-1] - on[0] + 1) * 1000.0 / HZ if len(on) else 0.0
        rr = np.diff(pt)
        for n in range(8, len(pt) - 1):
            ref = np.median(rr[n - 8:n]); wref = np.median(wid[n - 8:n]); aref = np.median(amp[n - 8:n])
            if not (0.4 < ref < 2.0) or amp[n] > 4.0 * aref: continue          # без ориентир или скок от електрода
            if rr[n - 1] < 0.85 * ref and wid[n] >= 1.25 * wref and rr[n] > 1.05 * ref: out.append(pt[n])
    return np.array(out)


def main():
    if len(sys.argv) < 2: print(__doc__); return 1
    import neurokit2 as nk, warnings
    warnings.filterwarnings('ignore')
    path = sys.argv[1]; t0 = time.time()
    T, V, cuts = load(path)
    bt, lab, L = our_beats(T, V, cuts)
    clear = bt[lab != 'X']
    out = dict(file=os.path.basename(path), hours=round((T[-1] - T[0]) / 3600.0, 2), our_beats=int(len(bt)), our_clear=int(len(clear)),
               our_weak=int((lab == 'W').sum()), methods={}, neurokit=nk.__version__)
    print('Запис: %s, %.2f часа, части без прекъсване: %d' % (out['file'], out['hours'], len(cuts) - 1))
    print('Нашата програма: %d удара (от тях ясни %d, слаби %d)' % (len(bt), len(clear), out['our_weak']))
    print('\n%-20s %9s  %s' % ('Метод', 'удари', 'съвпадение с нашите ясни удари / техни удари, които ние нямаме'))
    peaks_nk = None
    for key, name in METHODS:
        pk = []
        for a, b in zip(cuts[:-1], cuts[1:]):
            # на парчета по 5 минути: класическите методи нагласят прага си по целия подаден сигнал и едно силно
            # смущение ги "оглушава" за часове напред; парчетата се застъпват с 2 сек, за да няма изпуснат удар на шева
            for c in range(a, b, CHUNK):
                c2 = min(b, c + CHUNK + 2 * HZ)
                if c2 - c < HZ * 10: continue
                try:
                    x = nk.ecg_clean(V[c:c2], sampling_rate=HZ, method='neurokit')
                    _, info = nk.ecg_peaks(x, sampling_rate=HZ, method=key)
                    p = np.asarray(info['ECG_R_Peaks'], dtype=int); p = p[(p >= 0) & (p < min(CHUNK, c2 - c))]
                    pk.append(T[c + p])                      # истинският час на отчета (честотата не е точно 130 Hz)
                except Exception:
                    continue
        pk = np.concatenate(pk) if pk else np.array([])
        if key == 'neurokit': peaks_nk = pk
        hit = match(clear, pk); extra = len(pk) - match(pk, bt)
        out['methods'][key] = dict(name=name, beats=int(len(pk)), our_clear_found_pct=round(100.0 * hit / max(1, len(clear)), 2),
                                   extra_vs_ours=int(extra), extra_pct=round(100.0 * extra / max(1, len(pk)), 2))
        print('%-20s %9d  %.2f%% / %d (%.2f%%)' % (name, len(pk), 100.0 * hit / max(1, len(clear)), extra, 100.0 * extra / max(1, len(pk))))

    # Брояч 3: класическо правило (преждевременен + широк + пауза) върху ударите на NeuroKit
    try:
        cp = classic_pvc(T, V, cuts, peaks_nk if peaks_nk is not None else np.array([]))
        ours_w = bt[lab == 'W']; both = match(ours_w, cp, 0.12)
        out['classic_rule'] = dict(weak=int(len(cp)), ours_weak=int(len(ours_w)), both=int(both), only_ours=int(len(ours_w) - both), only_rule=int(len(cp) - match(cp, ours_w, 0.12)),
                                   burden_pct=round(100.0 * len(cp) / max(1, len(peaks_nk)), 2), ours_burden_pct=round(100.0 * len(ours_w) / max(1, len(clear)), 2))
        c = out['classic_rule']
        print('\nБрояч 3 - класическо правило (преждевременен + широк + пауза), върху ударите на NeuroKit:')
        print('  камерни по правилото: %d (товар %.2f%%)   по нашата програма: %d (товар %.2f%%)' % (c['weak'], c['burden_pct'], c['ours_weak'], c['ours_burden_pct']))
        print('  и двата ги броят: %d   само нашата: %d   само правилото: %d' % (c['both'], c['only_ours'], c['only_rule']))
    except Exception as ex:
        print('\nБрояч 3 не мина: %s: %s' % (type(ex).__name__, ex))

    # Край на Т-вълната: по една спокойна минута на всеки половин час (само нормални удари по нашето броене).
    # Началото на QRS по NeuroKit не се ползва: при отвеждането от гръден колан то попада върху P-вълната
    # (излизат QRS 280 ms и QT 620 ms, което е невъзможно). Сравнимото число е "от върха R до края на Т".
    rt = []; rrs = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        for s0 in range(a, b - 60 * HZ, 30 * 60 * HZ):
            t1 = T[s0]; k = (bt >= t1) & (bt < t1 + 60.0)
            if k.sum() < 40 or (lab[k] != 'N').mean() > 0.02: continue
            try:
                x = nk.signal_resample(V[s0:s0 + 60 * HZ], sampling_rate=HZ, desired_sampling_rate=500, method='FFT')
                x = nk.ecg_clean(x, sampling_rate=500, method='neurokit')
                _, info = nk.ecg_peaks(x, sampling_rate=500, method='neurokit'); r = np.asarray(info['ECG_R_Peaks'], dtype=float)
                if len(r) < 30: continue
                _, w = nk.ecg_delineate(x, r.astype(int), sampling_rate=500, method='dwt')
                to = np.asarray(w['ECG_T_Offsets'], dtype=float); n = min(len(to), len(r)); d = (to[:n] - r[:n]) * 2.0
                d = d[(d > 200) & (d < 600)]
                if len(d) >= 20: rt.append(float(np.median(d))); rrs.append(float(np.median(np.diff(r))) * 2.0)
            except Exception:
                continue
    if rt:
        res = dict(minutes=len(rt), rr=round(float(np.median(rrs))), r_to_t_end=round(float(np.median(rt))),
                   r_to_t_end_min=round(min(rt)), r_to_t_end_max=round(max(rt)))
        out['t_end_neurokit'] = res
        print('\nКрай на Т-вълната по NeuroKit2 (DWT), медиана от %d спокойни минути:' % len(rt))
        print('  от върха R до края на Т: %d ms (от %d до %d), при интервал между ударите %d ms' % (res['r_to_t_end'], res['r_to_t_end_min'], res['r_to_t_end_max'], res['rr']))
    if getattr(L, 'iv', None):
        o = L.iv; out['intervals_ours'] = {k: o[k] for k in ('rr', 'pr', 'qrs', 'qt', 'qtc_bazett', 'qtc_fridericia') if k in o}
        print('Интервали по нашата програма (последното измерване):')
        print('  интервал между ударите %s ms, PR %s ms, QRS %s ms, QT %s ms, QTc %s (Bazett) / %s (Fridericia)' % tuple(o.get(k) for k in ('rr', 'pr', 'qrs', 'qt', 'qtc_bazett', 'qtc_fridericia')))
    out['seconds'] = round(time.time() - t0)
    dst = path.replace('_ecg_', '_second_opinion_').rsplit('.', 1)[0] + '.json'
    if dst != path:
        json.dump(out, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print('\nЗаписано в', dst)
    return 0


if __name__ == '__main__':
    sys.exit(main())
