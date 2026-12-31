# -*- coding: utf-8 -*-
"""Проба без сензор: истински запис от Polar H10 (130 Hz) се превръща в поток от пакети, какъвто би пратил
Movesense на 200 Hz (с неравно закъснение и изпуснати пакети по избор), минава през movesense_gsp и ecg_live
и резултатът се сравнява с прякото броене.   python3 movesense_test.py PolarH10_ecg_....csv [минути] [дял изпуснати]"""
import csv, struct, sys, random
import numpy as np
import ecg_live as E, movesense_gsp as G


def load(path, minutes):
    v = []
    with open(path, encoding='utf-8') as f:
        next(f)
        for r in csv.reader(f):
            v.append(float(r[1]))
            if len(v) >= minutes * 60 * E.HZ: break
    return np.asarray(v)


def count(L):
    return dict(N=L.total['N'], W=L.total['W'], S=L.total['S'], X=L.total['X'], burden=round(L.pct_total(), 2), qtc=(L.iv or {}).get('qtc_fridericia'))


def main():
    path = sys.argv[1]; minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 20; drop = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    kind = sys.argv[4] if len(sys.argv) > 4 else 'int32'          # как сензорът праща пробите: int32 или int16
    x = load(path, minutes)
    A = E.LiveECG()
    for i in range(0, len(x), 73):
        ch = x[i:i + 73]; A.feed(ch, (i + len(ch) - 1) / E.HZ)
    # "сензорът": същата крива на 200 Hz, в единици на Movesense, на пакети по 16 проби
    n200 = int(len(x) * G.ECG_RATE / E.HZ); t200 = np.arange(n200) / G.ECG_RATE
    y = np.interp(t200, np.arange(len(x)) / E.HZ, x); cnt = np.round(y / G.UV_PER_COUNT).astype('<i4')
    dec = G.Decoder(); st = G.EcgStream(); B = E.LiveECG(); rnd = random.Random(1); boot = 123456; gaps = 0; fed = 0
    for i in range(0, n200 - 16, 16):
        if drop and rnd.random() < drop: continue
        ts = boot + int(round(1000.0 * i / G.ECG_RATE))
        pkt = bytes([G.DATA, G.REF_ECG]) + struct.pack('<I', ts) + cnt[i:i + 16].astype('<i2' if kind == 'int16' else '<i4').tobytes()
        arrive = 1000.0 + (i + 16) / G.ECG_RATE + rnd.uniform(0.01, 0.25)        # неравно закъснение по Bluetooth
        for ev in dec.feed(pkt):
            if ev[0] != 'ecg': continue
            uv, t_raw, out, t_last, gap = st.feed(ev[1], ev[2], arrive)
            if gap: gaps += 1; B.gap()
            if len(out): B.feed(out, t_last); fed += len(out)
    a, b = count(A), count(B)
    print('запис: %.1f мин, изпуснати пакети: %.1f%%, проби %s, разпозната ширина %s байта' % (len(x) / E.HZ / 60, 100 * drop, kind, dec.width))
    print('пряко (130 Hz)        :', a)
    print('през Movesense (200Hz):', b, '| подадени проби %d от %d, прекъсвания %d, изгубено %.1f сек' % (fed, len(x), gaps, st.lost_ms / 1000))
    return 0


if __name__ == '__main__':
    sys.exit(main())
