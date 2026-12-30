import os, sys, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dump
which, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
if which == 'icentia':
    dbp = os.path.join(dump.D, 'icentia11k'); db = 'icentia11k'; lead = None
    recs = sorted(f[:-4] for f in os.listdir(dbp) if f.endswith('.atr') and os.path.exists(os.path.join(dbp, f[:-4] + '.dat')) and os.path.exists(os.path.join(dbp, f[:-4] + '.hea')))
else:
    recs = dump.DS1 if which == 'ds1' else dump.DS2 if which == 'ds2' else sorted(f[:-4] for f in os.listdir(os.path.join(dump.D, 'incartdb')) if f.endswith('.atr'))
    db = 'incartdb' if which == 'incart' else 'mitdb'; lead = 'II' if which == 'incart' else None
rows = []
for r in recs[a:b]:
    try: rows.append(dump.run('exp_live4', db, r, lead))
    except Exception as e: print('skip', r, e)
pickle.dump(rows, open('f4_%s_%03d.pkl' % (which, a), 'wb')); print('DONE', which, a, len(rows))
