import numpy as np, pickle
d=np.load('af2.npz'); y=d['y']; rid=d['rid']; base=d['base']; t=d['t']; oof=d['oof']
info=pickle.load(open('rh_info.pkl','rb')); recs=pickle.load(open('cpsc_recs.pkl','rb'))
IV={k:(b,iv) for k,(b,rec,iv) in enumerate(info)}
for k,x in enumerate(recs): IV[10000+k]=('cpsc',[(a,bb,n) for a,bb,n in x['iv'] if n in('AFIB','AFL')])
def run(K,on,off):
    tot=dict(ep=0,hit=0,fa=0,far=0,nrec=0,h=0.0)
    for bs in ('mit','icentia','cpsc'):
        ep=hit=0; tAF=tAFon=0.0; fa=0; fa_recs=0; nonaf_h=0.0; nrec=0; tOn=tOnTrue=0.0
        for k,(b,iv) in IV.items():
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
            lo=300 if bs!='cpsc' else 0
            af=[(a,bb) for a,bb,n in iv if n=='AFIB' and bb-a>=30 and bb>lo]
            dtv=np.clip(np.diff(tt,prepend=tt[0]),0,30); inaf=np.zeros(len(s),bool); anyaf=np.zeros(len(s),bool)
            for a,bb in af: inaf|=(tt>=a)&(tt<bb)
            for a,bb,n in iv:
                if n in('AFIB','AFL'): anyaf|=(tt>=a-30)&(tt<bb+30)
            tAF+=dtv[inaf].sum(); tAFon+=dtv[inaf&state].sum(); tOn+=dtv[state].sum(); tOnTrue+=dtv[state&anyaf].sum()
            for a,bb in af:
                ep+=1; hit+= any(o[0]<bb and o[1]>max(a,lo) for o in ons)
            if not [1 for a,bb,n in iv if n in('AFIB','AFL')]:
                f=len(ons); nrec+=1; nonaf_h+=(tt[-1]-tt[0])/3600; fa+=f; fa_recs+= 1 if f else 0
        print('K%d on%.2f %-8s епизоди %d/%d (%.0f%%)  време в ПМ хванато %.0f%%  наше време вярно %.0f%%  лъжливи %d в %d от %d записа без ПМ (%.1f ч)'%(K,on,bs,hit,ep,100*hit/max(1,ep),100*tAFon/max(1,tAF),100*tOnTrue/max(1,tOn),fa,fa_recs,nrec,nonaf_h))
        tot['ep']+=ep;tot['hit']+=hit;tot['fa']+=fa;tot['far']+=fa_recs;tot['nrec']+=nrec;tot['h']+=nonaf_h
    print('  ОБЩО епизоди %d/%d (%.0f%%); лъжливи %d в %d от %d записа, %.0f ч => %.1f на 24 ч'%(tot['hit'],tot['ep'],100*tot['hit']/tot['ep'],tot['fa'],tot['far'],tot['nrec'],tot['h'],24*tot['fa']/tot['h']))
for a in ((16,0.9,0.4),(16,0.85,0.4),(12,0.9,0.4)): run(*a)
