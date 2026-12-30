import pickle, glob, sys, numpy as np, time
sys.path.insert(0, '.')
import t4, app_live as E, epi2
REF = {}
for f in glob.glob('e2_base_*.pkl'):
    for k, v in pickle.load(open(f, 'rb')).items(): REF[k] = v['ref']
def ov(a, b): return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
def labels(m, pv, ps, gate, thv, ths):
    lab = m['lab'].copy(); w = (pv >= thv) & ~gate; s = (ps >= ths) & ~gate & ~w
    lab[(lab == 'W') & ~w] = 'X'; lab[(lab == 'S') & ~s] = 'N'; lab[s] = 'S'; lab[w] = 'W'; return lab
def epis(m, lab):
    L = E.LiveECG(); rows = []
    for t, rr, l in zip(m['t'], m['rr'], lab):
        rr = None if rr != rr else float(rr); L._account(float(t), rr, str(l)); rows.append((float(t), rr, str(l), L.state, L.wrun))
    return epi2.episodes(rows), L
def evaluate(PV, PS, thv, ths, title, do_epi=True):
    d, meta, fold = t4.data(); out = {}; off = 0; print('=== ' + title)
    for base in ('mit', 'incart', 'icentia'):
        A = dict(vtp=0, vdet=0, vref=0, stp=0, sdet=0, sref=0); E2 = {k: [0, 0, 0, 0, 0.0, 0.0] for k in ('B', 'T', 'pair', 'run', 'VT')}
        off = 0
        for m in meta:
            n = m['n']; sl = slice(off, off + n); off += n
            if m['base'] != base: continue
            lab = labels(m, PV[sl], PS[sl], d['gate'][sl], thv, ths) if PV is not None else m['lab']
            exq = base == 'icentia'; nq = (m['ref'] != 'Q') if exq else np.ones(n, bool)
            w = (lab == 'W') & nq; s = (lab == 'S') & nq
            A['vtp'] += int((w & (m['ref'] == 'V')).sum()); A['vdet'] += int(w.sum()); A['vref'] += int((m['ref'] == 'V').sum()) + int((m['missed'] == 'V').sum())
            A['stp'] += int((s & (m['ref'] == 'S')).sum()); A['sdet'] += int(s.sum()); A['sref'] += int((m['ref'] == 'S').sum()) + int((m['missed'] == 'S').sum())
            if do_epi and m['rec'] in REF:
                O, L = epis(m, lab); R = REF[m['rec']]
                for k in E2:
                    for x in R[k]: E2[k][0] += 1; E2[k][1] += any(ov((x[0] - 2, x[1] + 2), (o[0] - .01, o[1] + .01)) > 0 for o in O[k]); E2[k][4] += x[1] - x[0]
                    for o in O[k]: E2[k][2] += 1; E2[k][3] += any(ov((x[0] - 2, x[1] + 2), (o[0] - .01, o[1] + .01)) > 0 for x in R[k]); E2[k][5] += sum(ov(x, o) for x in R[k])
        s = '%-8s камерни %4.1f/%4.1f  надкамерни %4.1f/%4.1f' % (base, 100.0 * A['vtp'] / max(1, A['vref']), 100.0 * A['vtp'] / max(1, A['vdet']), 100.0 * A['stp'] / max(1, A['sref']), 100.0 * A['stp'] / max(1, A['sdet']))
        if do_epi:
            for k, nm in (('B', 'бигем'), ('T', 'тригем'), ('pair', 'двойки'), ('run', 'серии'), ('VT', 'КТ')):
                a = E2[k]; s += ' | %s %d/%d (%.0f%%) верни %d/%d (%.0f%%) време %.0f%%' % (nm, a[1], a[0], 100.0 * a[1] / max(1, a[0]), a[3], a[2], 100.0 * a[3] / max(1, a[2]), 100.0 * a[5] / max(1, a[4]))
        print(s); out[base] = (A, E2)
    return out
if __name__ == '__main__':
    p1v = t4.gather('1yv'); p1s = t4.gather('1ys'); p2v = t4.gather('2yv'); p2s = t4.gather('2ys')
    evaluate(p1v, p1s, 0.5, 0.5, 'един модел, кръстосана проверка, праг 0,5')
    evaluate(p2v, p2s, 0.5, 0.5, 'два модела (с предишните удари), праг 0,5')
