import pickle, numpy as np, os
from common import *
from af_feat import *
import validate_db as V
m = pickle.load(open(os.path.expanduser('~/work/exp/d4_meta.pkl'), 'rb'))
X=[];y=[];g=[];rid=[];tt=[];base=[]
info=[]
for k,x in enumerate(m):
    db=DBDIR[x['base']]; p=os.path.join(D,db,x['rec'])
    h=V.read_header(p+'.hea'); t=x['t']; rr=x['rr']; dur=float(t[-1])+5 if len(t) else 0
    iv=intervals(p+'.atr',h['fs'],dur)
    cls=np.zeros(len(t),int)     # 0 друго, 1 AFIB, 2 AFL, 3 VT/VFL
    for a,b,n in iv:
        c={'AFIB':1,'WPWAF':1,'AFL':2,'VT':3,'VFL':3}.get(n,0)
        if c: cls[(t>=a)&(t<b)]=c
    info.append((x['base'],x['rec'],[(a,b,n) for a,b,n in iv if n in('AFIB','AFL','VT','VFL','WPWAF')]))
    ok=np.isfinite(rr)&(rr>200)&(rr<3000)
    for i in range(NB,len(t),4):
        w=rr[i-NB+1:i+1]
        if not ok[i-NB+1:i+1].all(): continue
        c=cls[i-NB+1:i+1]; fa=np.mean(c==1)
        lab = 1 if fa>=0.75 else (0 if (c==0).all() else (-2 if (c==2).mean()>=0.75 else -1))
        X.append(af_features(w)); y.append(lab); g.append(x['group']); rid.append(k); tt.append(t[i]); base.append(x['base'])
np.savez('af.npz',X=np.array(X),y=np.array(y),g=np.array(g),rid=np.array(rid),t=np.array(tt),base=np.array(base))
pickle.dump(info,open('rh_info.pkl','wb'))
y=np.array(y); print(len(y),{v:int((y==v).sum()) for v in (1,0,-1,-2)})
import collections; print(collections.Counter(np.array(base)[y==1]), len(set(np.array(g)[y==1])))
