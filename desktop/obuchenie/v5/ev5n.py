import sys, numpy as np, pickle
sys.path.insert(0, '.')
import b5, e5
d, meta, fold, base = b5.data()
def gather(t):
    p = np.zeros(len(fold), np.float32)
    for k in range(5): p[fold == k] = np.load('oof5_%s_%d.npy' % (t, k))
    return p
pv = gather('yv'); ps = gather('ys'); np.save('pv_new.npy', pv); np.save('ps_new.npy', ps)
e5.evaluate(pv, 'НОВ модел за слабите удари, кръстосана проверка по болни; надкамерните по правилото', d, meta, save='res_new.pkl')
for th in (0.5, 0.7, 0.85):
    e5.evaluate(pv, 'същото + ОБУЧЕН модел за надкамерните, праг %.2f' % th, d, meta, PS=ps, ths=th, save='res_new_s%.2f.pkl' % th)
