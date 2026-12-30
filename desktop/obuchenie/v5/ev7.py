import sys, numpy as np, pickle
sys.path.insert(0, '.'); sys.path.insert(0, '../v5')
import t4, ev4, e5
which = sys.argv[1]; thv = float(sys.argv[2]); ctx = float(sys.argv[3])
d, meta, fold = t4.data(); n = len(fold)
pv = t4.gather('1yv') if which == 'old' else np.load('../v5/pv_%s.npy' % which)[:n]
ev4.labels = lambda m, p, ps, gate, a, b: e5.labels_seq(m['lab'], p, gate, thv, ctx)
res = ev4.evaluate(pv, pv * 0, thv, 0.5, '%s %.2f/%.2f' % (which, thv, ctx)); pickle.dump(res, open('../v5/epi_%s_%.2f.pkl' % (which, thv), 'wb'))
