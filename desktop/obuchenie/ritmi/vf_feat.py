import numpy as np
HZ = 130.0
WN = int(4 * HZ)
_HANN = np.hanning(WN); _FR = np.fft.rfftfreq(WN, 1 / HZ)
def prep(x):
    """Висок филтър (минус пълзяща средна 0,6 s) и леко изглаждане."""
    x = np.asarray(x, float); n = int(0.6 * HZ) | 1
    c = np.cumsum(np.insert(x, 0, 0.0)); ma = (c[n:] - c[:-n]) / n
    ma = np.concatenate([np.full(n // 2, ma[0]), ma, np.full(len(x) - len(ma) - n // 2, ma[-1])])
    y = x - ma
    return np.convolve(y, np.ones(3) / 3, mode='same')
def vf_features(w):
    """w: 4 s филтриран сигнал. Връща (leak, f_dom, conc, iso, p2p)."""
    w = w - w.mean(); a = np.abs(w); s = a.sum(); ds = np.abs(np.diff(w)).sum()
    if s <= 0 or ds <= 0: return (1.0, 0.0, 0.0, 1.0, 0.0)
    N = int(np.pi * s / ds + 0.5); N = max(1, min(N, WN // 2))
    leak = float(np.abs(w[N:] + w[:-N]).sum() / (a[N:] + a[:-N]).sum())
    P = np.abs(np.fft.rfft(w * _HANN)) ** 2
    band = (_FR >= 1.0) & (_FR <= 10.0); k = int(np.argmax(np.where(band, P, 0))); f = float(_FR[k])
    tot = float(P[(_FR >= 0.5) & (_FR <= 40)].sum()) or 1.0
    conc = float(P[(_FR >= 0.7 * f) & (_FR <= 1.4 * f)].sum()) / tot
    mx = float(a.max())
    return (leak, f, conc, float(np.mean(a < 0.15 * mx)), float(w.max() - w.min()))
