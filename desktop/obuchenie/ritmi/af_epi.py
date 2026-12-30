import numpy as np, pickle, os, sys
d=np.load('af.npz'); y=d['y']; rid=d['rid']; base=d['base']; t=d['t']; oof=np.load('af_oof.npy')
info=pickle.load(open('rh_info.pkl','rb'))
def run(K,on,off):
    R={}
    for bs in ('mit','icentia'):
        ep=hit=0; tAF=tAFon=0.0; fa=0; fa_recs=0; nonaf_h=0.0; nrec=0; tOn=0.0; tOnTrue=0.0; lat=[]
        for k,(b,rec,iv) in enumerate(info):
            if b!=bs: continue
            s=np.nonzero(rid==k)[0]
            if len(s)<K: continue
            tt=t[s]; p=oof[s]; st=False; ons=[]; cur=None; state=np.zeros(len(s),bool)
            for i in range(len(s)):
                if i>=K-1:
                    md=np.median(p[i-K+1:i+1])
                    if not st and md>=on: st=True; cur=tt[i]
                    elif st and md<off: st=False; ons.append((cur,tt[i]))
                state[i]=st
            if st: ons.append((cur,tt[-1]))
            af=[(a,bb) for a,bb,n in iv if n in('AFIB',) and bb-a>=30 and bb>300]
            dtv=np.diff(tt,prepend=tt[0]); dtv=np.clip(dtv,0,30)
            inaf=np.zeros(len(s),bool)
            for a,bb in af: inaf|=(tt>=a)&(tt<bb)
            anyaf=np.zeros(len(s),bool)
            for a,bb,n in iv:
                if n in('AFIB','AFL'): anyaf|=(tt>=a-30)&(tt<bb+30)
            tAF+=dtv[inaf].sum(); tAFon+=dtv[inaf&state].sum(); tOn+=dtv[state].sum(); tOnTrue+=dtv[state&anyaf].sum()
            for a,bb in af:
                ep+=1; h=[o for o in ons if o[0]<bb and o[1]>max(a,300)]
                if h: hit+=1; lat.append(max(0,min(o[0] for o in h)-max(a,300)))
            f=[o for o in ons if not any(o[0]<bb+30 and o[1]>a-30 for a,bb,n in iv if n in('AFIB','AFL'))]
            if not iv: nrec+=1; nonaf_h+=(tt[-1]-tt[0])/3600; fa+=len(f); fa_recs+= 1 if f else 0
        R[bs]=(ep,hit,100*tAFon/max(1,tAF),100*tOnTrue/max(1,tOn),fa,fa_recs,nrec,nonaf_h,np.median(lat) if lat else -1)
    return R
for K,on,off in ((8,0.85,0.4),(12,0.85,0.4),(12,0.9,0.4),(16,0.9,0.4),(16,0.95,0.5)):
    R=run(K,on,off)
    for bs,v in R.items():
        print('K%d on%.2f %-8s епизоди %d/%d  време в AF хванато %.0f%%  наше време вярно %.0f%%  лъжливи %d в %d от %d записа без AF (%.1f ч)  закъснение %.0f s'%(K,on,bs,v[1],v[0],v[2],v[3],v[4],v[5],v[6],v[7],v[8]))
