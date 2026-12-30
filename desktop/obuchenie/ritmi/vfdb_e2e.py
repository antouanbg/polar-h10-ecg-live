import sys, os, numpy as np, pickle
from common import *
import validate_db as V, ecg_live as E
root=os.path.join(D,'vfdb'); recs=sorted(f[:-4] for f in os.listdir(root) if f.endswith('.atr')); part=int(sys.argv[1]); out=[]
for k,rec in enumerate(recs):
    if k%4!=part: continue
    x,fs,name=V.read_signal(root,rec); y=V.resample(x,fs,E.HZ)
    ev=[]; L=E.LiveECG(on_event=lambda t,k,d: ev.append((t,k))); t=0.0; st=[]
    for i in range(0,len(y),73):
        ch=y[i:i+73]; t+=len(ch)/E.HZ; L.feed(ch,t); st.append((t,L.vf_on))
    out.append((rec,intervals(os.path.join(root,rec+'.atr'),fs,len(x)/fs),ev,st))
pickle.dump(out,open('vfdb_e2e_%d.pkl'%part,'wb'))
