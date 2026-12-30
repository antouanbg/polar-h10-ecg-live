# Пуска опитния алгоритъм върху запис и пази за всеки намерен удар: наш етикет, признаци, еталонен клас.
import os, sys, numpy as np, pickle, importlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate_db as V
DS1 = "101 106 108 109 112 114 115 116 118 119 122 124 201 203 205 207 208 209 215 220 223 230".split()
DS2 = "100 103 105 111 113 117 121 123 200 202 210 212 213 214 219 221 222 228 231 232 233 234".split()
D = os.path.expanduser('~/mnt/.polar-h10-validation')
def run(mod, db, rec, lead=None):
    m = importlib.import_module(mod)
    x, fs, name = V.read_signal(os.path.join(D, db), rec, lead); ann = V.read_atr(os.path.join(D, db, rec + '.atr'))
    rt = np.array([s / fs for s, c in ann]); rc = np.array([V.AAMI[c] for s, c in ann])
    y = V.resample(x, fs, m.HZ); L = m.LiveECG(); t = 0.0
    for i in range(0, len(y), 73):
        ch = y[i:i + 73]; t += len(ch) / m.HZ; L.feed(ch, t)
    dt = np.array([b[0] for b in L.beats]); dl = np.array([b[2] for b in L.beats]); ft = np.array(L.feat) if hasattr(L, 'feat') and L.feat else np.zeros((len(dt), 5))
    ref = np.full(len(dt), '-', dtype='<U1'); used = np.zeros(len(rt), bool)
    for k, td in enumerate(dt):
        j = np.searchsorted(rt, td); best = -1
        for q in (j - 1, j):
            if 0 <= q < len(rt) and not used[q] and abs(rt[q] - td) <= 0.15 and (best < 0 or abs(rt[q] - td) < abs(rt[best] - td)): best = q
        if best >= 0: used[best] = True; ref[k] = rc[best]
    ok = dt >= 300.0
    missed = rc[(~used) & (rt >= 300.0)]
    return dict(rec=rec, t=dt[ok], lab=dl[ok], ref=ref[ok], feat=ft[ok], missed=missed)
def score(rows):
    tp = sum(int(((r['lab'] == 'W') & (r['ref'] == 'V')).sum()) for r in rows); det = sum(int((r['lab'] == 'W').sum()) for r in rows)
    refn = sum(int((r['ref'] == 'V').sum()) + int((r['missed'] == 'V').sum()) for r in rows)
    nb = sum(len(r['ref']) + len(r['missed']) for r in rows); fd = sum(int((r['ref'] == '-').sum()) for r in rows); ms = sum(len(r['missed']) for r in rows)
    return dict(V_ref=refn, V_det=det, V_tp=tp, sens=round(100.0 * tp / max(1, refn), 1), ppv=round(100.0 * tp / max(1, det), 1),
                qrs_sens=round(100.0 * (nb - ms) / max(1, nb), 2), qrs_ppv=round(100.0 * (nb - ms) / max(1, nb - ms + fd), 2))
if __name__ == '__main__':
    mod = sys.argv[1]; which = sys.argv[2]
    recs = DS1 if which == 'ds1' else DS2 if which == 'ds2' else sorted(f[:-4] for f in os.listdir(os.path.join(D, 'incartdb')) if f.endswith('.atr'))
    db = 'incartdb' if which == 'incart' else 'mitdb'; lead = 'II' if which == 'incart' else None
    rows = [run(mod, db, r, lead) for r in recs]
    pickle.dump(rows, open('%s_%s.pkl' % (mod, which), 'wb')); print(mod, which, score(rows))
