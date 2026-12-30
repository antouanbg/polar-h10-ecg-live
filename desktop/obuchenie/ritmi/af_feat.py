import numpy as np
NB = 32
def af_features(rr):
    """rr: последните NB интервала (ms). Връща списък признаци - само от интервалите."""
    r = np.asarray(rr, float); m = float(r.mean()); med = float(np.median(r)); d = np.diff(r); ad = np.abs(d)
    rm = float(np.sqrt(np.mean(d * d))) / m
    c = r - m; v = float(np.dot(c, c)) or 1.0
    ac1 = float(np.dot(c[1:], c[:-1])) / v; ac2 = float(np.dot(c[2:], c[:-2])) / v
    tp = float(np.mean((d[1:] * d[:-1]) < 0))
    h = np.histogram(np.clip(d / m, -0.5, 0.5), bins=16, range=(-0.5, 0.5))[0] / len(d); h = h[h > 0]
    ent = float(-(h * np.log(h)).sum()) / np.log(16)
    q25, q50, q75 = np.percentile(ad, [25, 50, 75])
    dev = np.abs(r - med) / med
    return [m, rm, float(np.mean(ad > 0.06 * m)), float(np.mean(dev > 0.08)), ac1, ac2, tp, ent,
            q50 / m, q25 / (q75 + 1e-9), float(np.std(r)) / m, float(np.mean(dev > 0.20)),
            float(np.percentile(r, 5)) / med, float(np.percentile(r, 95)) / med]
