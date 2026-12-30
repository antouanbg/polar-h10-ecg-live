import numpy as np, pickle, os, sys
from common import *; from vf_feat import *
import validate_db as V
info=pickle.load(open('rh_info.pkl','rb'))
part=int(sys.argv[1]); nparts=int(sys.argv[2]); out=[]
for k,(b,rec,iv) in enumerate(info):
    if k%nparts!=part: continue
    db=DBDIR[b]; x,fs,name=V.read_signal(os.path.join(D,db),rec,'II' if b=='incart' else None)
    if b=='icentia':
        d=x-np.median(x); kk=int(fs*2); tops=[np.max(np.abs(d[i:i+kk])) for i in range(0,len(d)-kk,kk)]; typ=float(np.median(tops)) if tops else 0
        if typ>0: x=d*(1000.0/typ)
    y=prep(V.resample(x,fs,HZ)); n=int(len(y)/HZ)-4
    F=np.array([vf_features(y[int(i*HZ):int(i*HZ)+WN]) for i in range(n)],dtype=np.float32)
    out.append((k,F))
pickle.dump(out,open('vf_%d.pkl'%part,'wb'))
