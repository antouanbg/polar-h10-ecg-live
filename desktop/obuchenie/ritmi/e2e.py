import sys, os, numpy as np
from common import *
import validate_db as V, ecg_live as E
def run(db, rec, lead=None):
    x,fs,name=V.read_signal(os.path.join(D,db),rec,lead); y=V.resample(x,fs,E.HZ)
    ev=[]; L=E.LiveECG(on_event=lambda t,k,d: ev.append((round(t),k))); t=0.0; afs=[]; vfs=[]
    for i in range(0,len(y),73):
        ch=y[i:i+73]; t+=len(ch)/E.HZ; L.feed(ch,t)
        if i%(73*16)==0: afs.append((t,L.af_on)); vfs.append((t,L.vf_on))
    iv=intervals(os.path.join(D,db,rec+'.atr'),fs,len(x)/fs)
    for nm,st in (('AFIB',afs),('VFL',vfs),('VT',vfs)):
        T=[(a,b) for a,b,n in iv if n==nm]
        if not T: continue
        tt=np.array([a for a,b in st]); on=np.array([b for a,b in st]); inn=np.zeros(len(tt),bool)
        for a,b in T: inn|=(tt>=a)&(tt<b)
        print(rec,nm,'епизоди %d, време %.0f s, наше "вкл" вътре %.0f%%, извън %.2f%%'%(len(T),sum(b-a for a,b in T),100*on[inn].mean() if inn.any() else 0,100*on[~inn].mean()))
    print(rec,'събития',[e for e in ev if 'мъждене' in e[1]][:12])
for r in sys.argv[1:]: run('mitdb',r)
