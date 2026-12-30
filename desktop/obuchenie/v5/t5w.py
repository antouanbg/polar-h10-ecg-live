import pickle, sys, numpy as np, time
sys.path.insert(0, '.')
import b5, e5, t5
from sklearn.ensemble import HistGradientBoostingClassifier as HGB
tag = sys.argv[1]; capP = int(sys.argv[2]); capN = int(sys.argv[3]); hp = dict(t5.HP)
if len(sys.argv) > 4: hp['max_iter'] = int(sys.argv[4])
d, meta, fold, base = b5.data(); y = d['yv']; keep = t5.km(d, base, y, np.random.RandomState(1)); X = d['X']
grp = np.array([m['group'] for m in meta])[d['rid']]; w = np.ones(len(y), np.float32)
ug, inv = np.unique(grp, return_inverse=True)
cp = np.bincount(inv[keep & y], minlength=len(ug)); cn = np.bincount(inv[keep & ~y], minlength=len(ug))
w = np.where(y, np.minimum(1.0, capP / np.maximum(1, cp[inv])), np.minimum(1.0, capN / np.maximum(1, cn[inv]))).astype(np.float32)
pv = np.zeros(len(y), np.float32)
for k in range(5):
    tr = keep & (fold != k); te = fold == k; m = HGB(**hp).fit(X[tr], y[tr], sample_weight=w[tr]); Xt = X[te]; p = np.zeros(int(te.sum()), np.float32)
    for i in range(0, len(p), 500000): p[i:i + 500000] = m.predict_proba(Xt[i:i + 500000])[:, 1]
    pv[te] = p
np.save('pv_%s.npy' % tag, pv); np.save('w_%s.npy' % tag, w)
e5.evaluate(pv, 'вариант %s: таван %d слаби и %d други на болен' % (tag, capP, capN), d, meta, save='res_%s.pkl' % tag)
