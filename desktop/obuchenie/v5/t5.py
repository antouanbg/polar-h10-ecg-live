import pickle, sys, numpy as np, time
sys.path.insert(0, '.')
import b5
from sklearn.ensemble import HistGradientBoostingClassifier as HGB
HP = dict(max_iter=200, max_depth=5, learning_rate=0.08, min_samples_leaf=40, l2_regularization=1.0, random_state=0)
def km(d, base, y, rng):
    rule = d['X'][:, b5.USE.index(26)]; r = rng.rand(len(y))
    return ((y) | d['yv'] | d['ys'] | (rule == 2) | (rule == 1) | (r < np.where(base == 'nsrdb', 0.06, 0.25))) & ~d['isq']
if __name__ == '__main__':
    target = sys.argv[1]; folds = sys.argv[2]
    d, meta, fold, base = b5.data(); y = d[target]; keep = km(d, base, y, np.random.RandomState(1)); X = d['X']
    if folds == 'final':
        t0 = time.time(); m = HGB(**HP).fit(X[keep], y[keep]); pickle.dump(m, open('model5_%s.pkl' % target, 'wb')); print('final', target, int(keep.sum()), '%.0f s' % (time.time() - t0))
    else:
        for k in [int(x) for x in folds.split(',')]:
            tr = keep & (fold != k); te = fold == k; t0 = time.time()
            m = HGB(**HP).fit(X[tr], y[tr]); p = np.zeros(int(te.sum()), np.float32); Xt = X[te]
            for i in range(0, len(p), 500000): p[i:i + 500000] = m.predict_proba(Xt[i:i + 500000])[:, 1]
            np.save('oof5_%s_%d.npy' % (target, k), p); print(target, 'fold', k, 'train', int(tr.sum()), '%.0f s' % (time.time() - t0)); sys.stdout.flush()
