import pickle, sys, numpy as np, collections
sys.path.insert(0, '.')
import b5
def labels_seq(lab, pv, gate, thv=0.5, ctxth=0.2):
    n = len(lab); out = np.empty(n, dtype='<U1'); p2 = p1 = p3 = ''
    for i in range(n):
        r = lab[i]
        if gate[i]: l = 'X'
        else:
            th = ctxth if ((p2 == 'W' and p1 == 'N') or p1 == 'W' or (p3 == 'W' and p2 == 'N' and p1 == 'N')) else thv
            l = 'W' if pv[i] >= th else ('X' if r == 'W' else r)
        out[i] = l; p3 = p2; p2 = p1; p1 = l
    return out
def evaluate(PV, title, d=None, meta=None, PS=None, ths=0.5, save=None):
    if d is None: d, meta, fold, base = b5.data()
    print('=== ' + title); off = 0; A = collections.defaultdict(lambda: collections.Counter()); err = collections.defaultdict(list); LAB = []
    for m in meta:
        n = m['n']; sl = slice(off, off + n); off += n; b = m['base']
        lab = labels_seq(m['lab'], PV[sl], d['gate'][sl]) if PV is not None else m['lab'].copy()
        if PS is not None:
            g = d['gate'][sl]; s = (PS[sl] >= ths) & ~g & (lab != 'W'); lab[(lab == 'S') & ~s] = 'N'; lab[s] = 'S'
        LAB.append(lab)
        nq = (m['ref'] != 'Q') if b == 'icentia' else np.ones(n, bool); w = (lab == 'W') & nq; s = (lab == 'S') & nq; a = A[b]
        a['vtp'] += int((w & (m['ref'] == 'V')).sum()); a['vdet'] += int(w.sum()); a['vref'] += int((m['ref'] == 'V').sum()) + int((m['missed'] == 'V').sum())
        a['stp'] += int((s & (m['ref'] == 'S')).sum()); a['sdet'] += int(s.sum()); a['sref'] += int((m['ref'] == 'S').sum()) + int((m['missed'] == 'S').sum())
        a['n'] += n; a['sec'] += float(m['t'][-1] - m['t'][0]) if n else 0
        nref = n - int((m['ref'] == '-').sum()) + len(m['missed']); tr = 100.0 * ((m['ref'] == 'V').sum() + (m['missed'] == 'V').sum()) / max(1, nref)
        err[b].append(abs(100.0 * (lab == 'W').sum() / max(1, (lab != 'X').sum()) - tr))
    R = {}
    for b in ('mit', 'incart', 'icentia', 'svdb', 'ltdb', 'nsrdb', 'mit_aug'):
        a = A[b]
        if not a['n']: continue
        fpd = 86400.0 * (a['vdet'] - a['vtp']) / max(1, a['sec'])
        R[b] = dict(vs=100.0 * a['vtp'] / max(1, a['vref']), vp=100.0 * a['vtp'] / max(1, a['vdet']), ss=100.0 * a['stp'] / max(1, a['sref']), sp=100.0 * a['stp'] / max(1, a['sdet']), fpd=fpd, vref=a['vref'], sref=a['sref'], e50=float(np.median(err[b])), e90=float(np.percentile(err[b], 90)))
        print('%-8s камерни: хванати %5.1f%%  верни %5.1f%%  (%6d истински)  лъжливи %6.0f на 24 ч | товар грешка %.2f / %.2f | надкамерни %5.1f / %5.1f (%d)' % (b, R[b]['vs'], R[b]['vp'], a['vref'], fpd, R[b]['e50'], R[b]['e90'], R[b]['ss'], R[b]['sp'], a['sref']))
    if save: pickle.dump((R, LAB), open(save, 'wb'))
    return R, LAB
if __name__ == '__main__':
    import os
    d, meta, fold, base = b5.data(); old = pickle.load(open(os.path.expanduser('~/work/exp/model4.pkl'), 'rb'))
    pv = np.zeros(len(fold), np.float32)
    for i in range(0, len(pv), 500000): pv[i:i + 500000] = old.predict_proba(d['X'][i:i + 500000])[:, 1]
    np.save('pv_old.npy', pv)
    evaluate(None, 'само правилата', d, meta)
    evaluate(pv, 'сегашният модел 2.1 (новите бази не ги е виждал; старите три - върху обучаващите данни)', d, meta, save='res_old.pkl')
