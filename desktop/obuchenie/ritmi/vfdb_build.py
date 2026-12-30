import numpy as np, pickle, os, sys
from common import *; from vf_feat import *
import validate_db as V
root=os.path.join(D,'vfdb'); recs=sorted(f[:-4] for f in os.listdir(root) if f.endswith('.atr'))
out=[]
for rec in recs:
    for ch in (0,1):
        h=V.read_header(os.path.join(root,rec+'.hea'))
        x,fs,name=V.read_signal(root,rec,h['sigs'][ch]['name']) if ch else V.read_signal(root,rec)
        y=prep(V.resample(x,fs,HZ)); n=int(len(y)/HZ)-4
        F=np.array([vf_features(y[int(i*HZ):int(i*HZ)+WN]) for i in range(n)],dtype=np.float32)
        iv=intervals(os.path.join(root,rec+'.atr'),fs,len(x)/fs)
        out.append((rec,ch,F,iv))
        if ch==0 and h['sigs'][0]['name']==h['sigs'][1]['name']: pass
pickle.dump(out,open('vfdb_feat.pkl','wb')); print(len(out))
