import sys, os, time, pickle, numpy as np
from common import *
import validate_db as V, ecg_live as E
root=os.path.join(D,'cpsc2021'); recs=[]
for dp,dn,fn in os.walk(root):
    for f in fn:
        if f.endswith('.atr') and os.path.exists(os.path.join(dp,f[:-4]+'.dat')): recs.append(os.path.join(dp,f[:-4]))
recs.sort(); part=int(sys.argv[1]); t00=time.time(); done=0
for k,p in enumerate(recs):
    if k%4!=part: continue
    out='cpsc/%s.pkl'%os.path.basename(p)
    if os.path.exists(out): done+=1; continue
    if time.time()-t00>140: break
    h=V.read_header(p+'.hea'); names=[s['name'] for s in h['sigs']]
    x,fs,name=V.read_signal(os.path.dirname(p),os.path.basename(p),'II' if 'II' in names else None)
    y=V.resample(x,fs,E.HZ); L=E.LiveECG(); t=0.0
    for i in range(0,len(y),73):
        ch=y[i:i+73]; t+=len(ch)/E.HZ; L.feed(ch,t)
    iv=intervals(p+'.atr',fs,len(x)/fs)
    pickle.dump(dict(rec=os.path.basename(p),t=np.array([b[0] for b in L.beats]),rr=np.array([b[1] if b[1] else np.nan for b in L.beats],float),lab=np.array([b[2] for b in L.beats]),iv=iv,dur=len(x)/fs,lead=name,ev=dict(L.events)),open(out,'wb')); done+=1
print('част',part,'готови',done)
