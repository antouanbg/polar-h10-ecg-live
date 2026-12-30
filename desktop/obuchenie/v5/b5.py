import pickle, glob, os, sys, numpy as np, collections, time
sys.path.insert(0, '.')
NF = 41; USE = [i for i in range(NF) if i != 27]; K = 5
def build():
    d = np.load(os.path.expanduser('~/work/exp/d4.npz')); meta = pickle.load(open(os.path.expanduser('~/work/exp/d4_meta.pkl'), 'rb'))
    X = [d['X']]; yv = [d['yv']]; ys = [d['ys']]; rid = [d['rid']]; isq = [d['isq']]; gate = [d['gate']]
    oldfold = {m['group']: m['fold'] for m in meta}; rng = np.random.RandomState(5); k = len(meta); newfold = {}
    for f in sorted(glob.glob('seg/*.pkl')):
        r = pickle.load(open(f, 'rb'))
        if r is None or 'error' in r or len(r['t']) < 200 or np.mean(r['ref'] == '-') > 0.2: continue
        base = 'mit_aug' if r['aug'] else r['db']
        g = ('mit_201' if r['rec'] == '202' else 'mit_' + r['rec']) if r['db'] == 'mitdb' else r['db'] + '_' + r['rec']
        if g in oldfold: fo = oldfold[g]
        else:
            if g not in newfold: newfold[g] = int(rng.randint(K))
            fo = newfold[g]
        F = np.array(r['feat'], np.float32); x = np.where(np.isnan(F[:, USE]), -9.0, F[:, USE]).astype(np.float32); n = len(x)
        X.append(x); yv.append(r['ref'] == 'V'); ys.append(r['ref'] == 'S'); rid.append(np.full(n, k)); isq.append(r['ref'] == 'Q'); gate.append(F[:, 27] > 0)
        meta.append(dict(base=base, group=g, rec=r['rec'] + ('@%02d' % r['h0']) + (('+' + r['aug'][0]) if r['aug'] else ''), fold=fo, n=n, t=r['t'], lab=r['lab'], ref=r['ref'], missed=r['missed'], rr=F[:, 20])); k += 1
    np.savez('d5.npz', X=np.vstack(X), yv=np.concatenate(yv), ys=np.concatenate(ys), rid=np.concatenate(rid), isq=np.concatenate(isq), gate=np.concatenate(gate))
    pickle.dump(meta, open('d5_meta.pkl', 'wb'))
    c = collections.Counter(); 
    for m in meta: c[m['base']] += m['n']
    print('редове', sum(m['n'] for m in meta), 'записи', len(meta), dict(c), 'нови групи по дял', collections.Counter(newfold.values()))
def data():
    d = np.load('d5.npz'); meta = pickle.load(open('d5_meta.pkl', 'rb')); fold = np.array([m['fold'] for m in meta])[d['rid']]; base = np.array([m['base'] for m in meta])[d['rid']]
    return d, meta, fold, base
if __name__ == '__main__': build()
