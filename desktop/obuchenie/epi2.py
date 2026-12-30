# Епизоди по подредбата на ударите: същото правило, пуснато върху етикетите на кардиолозите (еталон) и върху нашите.
import os, sys, json, pickle, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dump, validate_db as V, app_live as E
def episodes(rows):
    """rows: (t, rr, lab, state, wrun) -> интервали за B, T, VT и броя двойки и серии."""
    res = {'B': [], 'T': [], 'VT': [], 'pair': [], 'run': []}
    def spans(flag, back):
        out = []; k = 0
        while k < len(rows):
            if flag(rows[k]):
                j = k
                while j + 1 < len(rows) and flag(rows[j + 1]): j += 1
                out.append((rows[max(0, k - back)][0], rows[j][0])); k = j + 1
            else: k += 1
        return out
    res['B'] = spans(lambda r: r[3] == 'бигеминия', 4); res['T'] = spans(lambda r: r[3] == 'тригеминия', 6)
    k = 0
    while k < len(rows):
        if rows[k][2] == 'W':
            j = k
            while j + 1 < len(rows) and rows[j + 1][2] == 'W': j += 1
            n = j - k + 1
            if n == 2: res['pair'].append((rows[k][0], rows[j][0]))
            if n >= 3:
                res['run'].append((rows[k][0], rows[j][0]))
                rr = [rows[q][1] for q in range(k + 1, j + 1) if rows[q][1]]
                if rr and 60000.0 / (sum(rr) / len(rr)) > 100: res['VT'].append((rows[k][0], rows[j][0]))
            k = j + 1
        else: k += 1
    for key in res: res[key] = [(a, b) for a, b in res[key] if a > 300]
    return res
def one(db, rec, lead=None):
    x, fs, name = V.read_signal(os.path.join(dump.D, db), rec, lead); y = V.resample(x, fs, E.HZ)
    L = E.LiveECG(); t = 0.0; rows = []; n0 = 0
    for i in range(0, len(y), 73):
        ch = y[i:i + 73]; t += len(ch) / E.HZ; L.feed(ch, t)
        for b in L.beats[n0:]: rows.append((b[0], b[1], b[2], L.state, L.wrun))
        n0 = len(L.beats)
    ann = V.read_atr(os.path.join(dump.D, db, rec + '.atr')); R = E.LiveECG(); rr0 = []; prev = None
    for s, c in ann:
        tt = s / fs; cl = V.AAMI[c]; lab = 'W' if cl == 'V' else ('X' if cl == 'Q' else 'N')
        rr = (tt - prev) * 1000.0 if prev is not None else None; prev = tt
        R._account(tt, rr, lab); rr0.append((tt, rr, lab, R.state, R.wrun))
    return dict(ours=episodes(rows), ref=episodes(rr0))
if __name__ == '__main__':
    which, a, b, tag = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    if which == 'icentia':
        dbp = os.path.join(dump.D, 'icentia11k'); db = 'icentia11k'; lead = None
        recs = sorted(f[:-4] for f in os.listdir(dbp) if f.endswith('.atr') and os.path.exists(os.path.join(dbp, f[:-4] + '.dat')) and os.path.exists(os.path.join(dbp, f[:-4] + '.hea')))
        split = json.load(open(os.path.join(dbp, 'SPLIT.json'))); part = sys.argv[5]; recs = [r for r in recs if split.get(r) == part]
    else:
        recs = dump.DS1 if which == 'ds1' else dump.DS2 if which == 'ds2' else sorted(f[:-4] for f in os.listdir(os.path.join(dump.D, 'incartdb')) if f.endswith('.atr'))
        db = 'incartdb' if which == 'incart' else 'mitdb'; lead = 'II' if which == 'incart' else None
    out = {}
    for r in recs[a:b]:
        try: out[r] = one(db, r, lead)
        except Exception as e: print('skip', r, e)
    pickle.dump(out, open('e2_%s_%s_%03d.pkl' % (tag, which + (sys.argv[5] if which == 'icentia' else ''), a), 'wb'))
