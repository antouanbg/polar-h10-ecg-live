import pickle, glob, json, os, sys, numpy as np, time
from sklearn.ensemble import HistGradientBoostingClassifier as HGB
sys.path.insert(0, '.')
NF = 41; USE = [i for i in range(NF) if i != 27]; K = 5
HP = dict(max_iter=200, max_depth=5, learning_rate=0.08, min_samples_leaf=40, l2_regularization=1.0, random_state=0)
def load(pat):
    rows = []
    for f in sorted(glob.glob(pat)): rows += pickle.load(open(f, 'rb'))
    return rows
def build():
    D = os.path.expanduser('~/mnt/.polar-h10-validation'); sets = []
    for base, pat in (('mit', 'f4_ds1_*.pkl'), ('mit', 'f4_ds2_*.pkl'), ('incart', 'f4_incart_*.pkl'), ('icentia', 'f4_icentia_*.pkl')):
        for r in load(pat):
            if base == 'incart':
                g = 'I?'
                for l in open(os.path.join(D, 'incartdb', r['rec'] + '.hea')):
                    if 'patient' in l: g = 'incart_p' + l.split('patient')[1].strip()
            elif base == 'mit': g = 'mit_201' if r['rec'] == '202' else 'mit_' + r['rec']
            else: g = r['rec']
            sets.append((base, g, r))
    X = []; yv = []; ys = []; rid = []; isq = []; gate = []; meta = []
    groups = sorted(set(g for _, g, _ in sets)); rng = np.random.RandomState(0); perm = rng.permutation(len(groups)); fold_of = {groups[i]: k % K for k, i in enumerate(perm)}
    for k, (base, g, r) in enumerate(sets):
        F = np.array(r['feat'], np.float32); f = np.where(np.isnan(F[:, USE]), -9.0, F[:, USE]).astype(np.float32)
        X.append(f); yv.append(r['ref'] == 'V'); ys.append(r['ref'] == 'S'); rid.append(np.full(len(f), k)); isq.append(r['ref'] == 'Q'); gate.append(F[:, 27] > 0)
        meta.append(dict(base=base, group=g, rec=r['rec'], fold=fold_of[g], n=len(f), t=r['t'], lab=r['lab'], ref=r['ref'], missed=r['missed'], rr=F[:, 20]))
    np.savez('d4.npz', X=np.vstack(X), yv=np.concatenate(yv), ys=np.concatenate(ys), rid=np.concatenate(rid), isq=np.concatenate(isq), gate=np.concatenate(gate))
    pickle.dump(meta, open('d4_meta.pkl', 'wb')); print('редове', sum(m['n'] for m in meta), 'записи', len(meta), 'групи', len(groups))
def data():
    d = np.load('d4.npz'); meta = pickle.load(open('d4_meta.pkl', 'rb')); fold = np.array([m['fold'] for m in meta])[d['rid']]
    return d, meta, fold
def keep_mask(d, y, rng):
    rule = d['X'][:, USE.index(26)]
    return ((y) | d['yv'] | d['ys'] | (rule == 2) | (rule == 1) | (rng.rand(len(y)) < 0.25)) & ~d['isq']
def oof(target, Xfull, tag, folds):
    d, meta, fold = data(); y = d[target]; rng = np.random.RandomState(1); km = keep_mask(d, y, rng)
    for k in folds:
        tr = (fold != k) & km; te = fold == k; t0 = time.time()
        m = HGB(**HP).fit(Xfull[tr], y[tr]); p = m.predict_proba(Xfull[te])[:, 1].astype(np.float32)
        np.save('oof_%s_%d.npy' % (tag, k), p); print(tag, 'fold', k, 'train', int(tr.sum()), '%.0f сек' % (time.time() - t0)); sys.stdout.flush()
def gather(tag):
    d, meta, fold = data(); p = np.zeros(len(fold), np.float32)
    for k in range(K): p[fold == k] = np.load('oof_%s_%d.npy' % (tag, k))
    return p
def ctx(pv, ps, rid):
    """Признаци от вероятностите на предишните удари в същия запис (само назад)."""
    n = len(pv); C = np.zeros((n, 9), np.float32); start = np.r_[0, np.nonzero(np.diff(rid))[0] + 1]; first = np.zeros(n, np.int64); first[start] = start; first = np.maximum.accumulate(first)
    idx = np.arange(n)
    for j, (src, lag) in enumerate(((pv, 1), (pv, 2), (pv, 3), (pv, 4), (ps, 1), (ps, 2))):
        v = np.zeros(n, np.float32); ok = idx - lag >= first; v[ok] = src[idx[ok] - lag]; C[:, j] = v
    C[:, 6] = np.maximum.reduce([C[:, 0], C[:, 1], C[:, 2], C[:, 3]]); C[:, 7] = (C[:, :4] >= 0.5).sum(axis=1); C[:, 8] = C[:, 1] * C[:, 3]
    return C
if __name__ == '__main__':
    step = sys.argv[1]
    if step == 'build': build()
    elif step == 'oof1':
        d, meta, fold = data(); oof(sys.argv[2], d['X'], '1' + sys.argv[2], [int(x) for x in sys.argv[3].split(',')])
    elif step == 'oof2':
        d, meta, fold = data(); pv = gather('1yv'); ps = gather('1ys')
        X2 = np.hstack([d['X'], pv[:, None], ps[:, None], ctx(pv, ps, d['rid'])]); oof(sys.argv[2], X2, '2' + sys.argv[2], [int(x) for x in sys.argv[3].split(',')])
