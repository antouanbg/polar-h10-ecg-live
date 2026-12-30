# Един отрязък от запис -> признаци за всеки удар (същата програма като при предишното обучение), с възможност за добавен шум.
import os, sys, numpy as np, pickle, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate_db as V, exp_live4 as M
D = os.path.expanduser('~/mnt/.polar-h10-validation')
_noise = {}
def noise(kind, fs_to):
    if kind not in _noise:
        x, fs, _ = V.read_signal(os.path.join(D, 'nstdb'), kind); x = x - np.median(x)
        _noise[kind] = V.resample(x, fs, fs_to)
    return _noise[kind]
def run(db, rec, lead, h0, h1, warm=120.0, aug=None, seed=0):
    x, fs, name = V.read_signal(os.path.join(D, db), rec, lead); ann = V.read_atr(os.path.join(D, db, rec + '.atr'))
    a = int(h0 * 3600 * fs); b = min(len(x), int(h1 * 3600 * fs)) if h1 else len(x)
    if b - a < fs * 600: return None
    x = x[a:b]
    rt = np.array([s / fs for s, c in ann]) - a / fs; rc = np.array([V.AAMI[c] for s, c in ann]); k = (rt >= 0) & (rt < len(x) / fs); rt, rc = rt[k], rc[k]
    if aug:                                              # шум от nstdb на 2-минутни отрязъци (2 мин чисто, 2 мин с шум), ниво по размаха на ударите
        kind, snr_db = aug; nz = noise(kind, fs); rng = np.random.RandomState(seed); o = rng.randint(0, len(nz) - 1)
        nz = np.resize(np.roll(nz, -o), len(x))
        d = x - np.median(x); w = int(fs * 2); pp = np.median([np.ptp(d[i:i + w]) for i in range(0, len(d) - w, w * 5)])
        S = (pp ** 2) / 8.0; N = np.mean(nz ** 2); g = np.sqrt(S / (N * 10 ** (snr_db / 10.0)))      # както в nstdb: мощност на сигнала по размаха на QRS
        gate = ((np.arange(len(x)) // int(fs * 120)) % 2) == 1
        x = x + g * nz * gate
    y = V.resample(x, fs, M.HZ); L = M.LiveECG(); t = 0.0
    for i in range(0, len(y), 73):
        ch = y[i:i + 73]; t += len(ch) / M.HZ; L.feed(ch, t)
    dt = np.array([q[0] for q in L.beats]); dl = np.array([q[2] for q in L.beats]); ft = np.array(L.feat)
    ref = np.full(len(dt), '-', dtype='<U1'); used = np.zeros(len(rt), bool)
    for k, td in enumerate(dt):
        j = np.searchsorted(rt, td); best = -1
        for q in (j - 1, j):
            if 0 <= q < len(rt) and not used[q] and abs(rt[q] - td) <= 0.15 and (best < 0 or abs(rt[q] - td) < abs(rt[best] - td)): best = q
        if best >= 0: used[best] = True; ref[k] = rc[best]
    ok = dt >= warm
    if rt.size and ok.any():                             # край без бележки (nsrdb): режем след последната бележка
        ok &= dt <= rt[-1] + 1.0
    return dict(rec=rec, db=db, h0=h0, t=dt[ok] + h0 * 3600, lab=dl[ok], ref=ref[ok], feat=ft[ok], missed=rc[(~used) & (rt >= warm)], aug=aug, nann=len(rt), hours=len(x) / fs / 3600)
if __name__ == '__main__':
    t0 = time.time(); r = run(sys.argv[1], sys.argv[2], None, float(sys.argv[3]), float(sys.argv[4]))
    import collections
    print(r['hours'], len(r['t']), collections.Counter(r['ref'].tolist()), collections.Counter(r['lab'].tolist()), '%.0f s' % (time.time() - t0))
