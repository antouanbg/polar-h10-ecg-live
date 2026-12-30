import os, sys, time, pickle, numpy as np
sys.path.insert(0, '.')
import validate_db as V, run5
_rs = V.read_signal
def read_signal(db, rec, lead=None):                      # добавя формат 310 (един запис от ltdb)
    h = V.read_header(os.path.join(db, rec + '.hea'))
    if h['sigs'][0]['fmt'] != '310': return _rs(db, rec, lead)
    w = np.fromfile(os.path.join(db, h['sigs'][0]['file']), dtype='<u2'); w = w[:len(w) // 2 * 2].reshape(-1, 2).astype(np.int32)
    s1 = (w[:, 0] >> 1) & 0x3FF; s2 = (w[:, 1] >> 1) & 0x3FF; s3 = ((w[:, 0] >> 11) & 0x1F) | (((w[:, 1] >> 11) & 0x1F) << 5)
    for s in (s1, s2, s3): s[s > 511] -= 1024
    q = h['sigs'][0]; return (s1 - q['base']) / q['gain'] * 1000.0, h['fs'], q['name']
V.read_signal = read_signal
D = run5.D; J = []
PACED = ('102', '104', '107', '217')
for r in sorted(f[:-4] for f in os.listdir(os.path.join(D, 'svdb')) if f.endswith('.atr')): J.append(('svdb', r, 0, 0, 120.0, None))
for db, seg in (('ltdb', 2), ('nsrdb', 2)):
    for r in sorted(f[:-4] for f in os.listdir(os.path.join(D, db)) if f.endswith('.atr')):
        for h in range(0, 26, seg): J.append((db, r, h, h + seg, 120.0, None))
for r in sorted(f[:-4] for f in os.listdir(os.path.join(D, 'mitdb')) if f.endswith('.atr')):
    if r in PACED: continue
    J.append(('mitdb', r, 0, 0, 300.0, ('em', 6))); J.append(('mitdb', r, 0, 0, 300.0, ('ma', 6)))
if __name__ == '__main__':
    part = int(sys.argv[1]); t0 = time.time(); done = 0; left = 0
    for k, (db, r, h0, h1, warm, aug) in enumerate(J):
        if k % 4 != part: continue
        out = 'seg/%s_%s_%02d%s.pkl' % (db, r, h0, ('_' + aug[0]) if aug else '')
        if os.path.exists(out): done += 1; continue
        if time.time() - t0 > 145: left += 1; continue
        try: res = run5.run(os.path.basename(db), r, None, h0, h1, warm, aug, seed=k)
        except Exception as e: res = dict(error=str(e)); print('ERR', db, r, h0, e)
        pickle.dump(res, open(out, 'wb')); done += 1
    print('част', part, 'готови', done, 'остават', left)
