import sys, numpy as np, pickle
sys.path.insert(0, '.')
import t4, ev4
def labels_seq(m, pv, ps, gate, thv, ths, ctxth=0.2):
    lab = m['lab']; n = len(lab); out = np.empty(n, dtype='<U1'); p2 = ''; p1 = ''; p3 = ''
    for i in range(n):
        r = lab[i]
        if gate[i]: l = 'X'
        else:
            th = ctxth if ((p2 == 'W' and p1 == 'N') or p1 == 'W' or (p3 == 'W' and p2 == 'N' and p1 == 'N')) else thv
            l = 'W' if pv[i] >= th else ('X' if r == 'W' else r)
        out[i] = l; p3 = p2; p2 = p1; p1 = l
    return out
ev4.labels = labels_seq
p1v = t4.gather('1yv'); res = ev4.evaluate(p1v, p1v * 0, 0.5, 0.5, 'версия 2.1.0: кръстосана проверка по пациенти, праг 0,5 / 0,2 на очаквано място; надкамерните по правила')
pickle.dump(res, open('table_210.pkl', 'wb'))
# товар: грешка по записи
d, meta, fold = t4.data(); off = 0; err = {'mit': [], 'incart': [], 'icentia': []}
for m in meta:
    n = m['n']; sl = slice(off, off + n); off += n
    lab = labels_seq(m, p1v[sl], None, d['gate'][sl], 0.5, 0.5)
    nref = n - int((m['ref'] == '-').sum()) + len(m['missed']); tr = 100.0 * ((m['ref'] == 'V').sum() + (m['missed'] == 'V').sum()) / max(1, nref)
    ours = 100.0 * (lab == 'W').sum() / max(1, (lab != 'X').sum()); err[m['base']].append(abs(ours - tr))
for b, e in err.items(): print(b, 'грешка в товара: медиана %.2f, 90-и процентил %.2f' % (np.median(e), np.percentile(e, 90)))
