import pickle, numpy as np, os, glob, collections
from af_feat import *
from sklearn.ensemble import HistGradientBoostingClassifier as H
d=np.load('af.npz'); X0=d['X']; y0=d['y'].copy(); g0=d['g']; r0=d['rid']; t0=d['t']; b0=d['base']
y0[(b0=='incart')&(y0==1)]=-1                      # бележките за ПМ в INCART не са систематични
X=[];y=[];g=[];rid=[];tt=[]; recs=[]
for k,f in enumerate(sorted(glob.glob('cpsc/*.pkl'))):
    x=pickle.load(open(f,'rb')); t=x['t']; rr=x['rr']; recs.append(x)
    cls=np.zeros(len(t),int)
    for a,b,n in x['iv']:
        c={'AFIB':1,'AFL':2}.get(n,0)
        if c: cls[(t>=a)&(t<b)]=c
    ok=np.isfinite(rr)&(rr>200)&(rr<3000)
    for i in range(NB,len(t),4):
        if not ok[i-NB+1:i+1].all(): continue
        c=cls[i-NB+1:i+1]; fa=np.mean(c==1)
        lab=1 if fa>=0.75 else (0 if (c==0).all() else (-2 if (c==2).mean()>=0.75 else -1))
        X.append(af_features(rr[i-NB+1:i+1])); y.append(lab); g.append('c'+x['rec'].split('_')[1]); rid.append(10000+k); tt.append(t[i])
X=np.array(X);y=np.array(y);g=np.array(g);rid=np.array(rid);tt=np.array(tt)
print('CPSC прозорци',len(y),{v:int((y==v).sum()) for v in (1,0,-1,-2)},'болни',len(set(g)),'с ПМ',len(set(g[y==1])))
old=pickle.load(open('af_model.pkl','rb')); pc=old.predict_proba(X)[:,1]
for th in (0.5,0.85,0.9): 
    s=y>=0; p=pc[s]>=th; yy=y[s]==1
    print('СТАР модел върху CPSC (не я е виждал), праг %.2f: чувств. %.1f%%  специф. %.2f%%  точност %.1f%%'%(th,100*(p&yy).sum()/yy.sum(),100*((~p)&(~yy)).sum()/(~yy).sum(),100*(p&yy).sum()/max(1,p.sum())))
XA=np.vstack([X0,X]); yA=np.concatenate([y0,y]); gA=np.concatenate([g0,g]); rA=np.concatenate([r0,rid]); tA=np.concatenate([t0,tt]); bA=np.concatenate([b0,np.array(['cpsc']*len(y))])
ug=np.unique(gA); rng=np.random.RandomState(0); fold={u:rng.randint(5) for u in ug}; f=np.array([fold[u] for u in gA])
P=dict(max_iter=150,max_depth=4,learning_rate=0.08,min_samples_leaf=60,l2_regularization=1.0,class_weight='balanced',random_state=0)
tr=yA>=0; oof=np.full(len(yA),np.nan)
for k in range(5):
    a=tr&(f!=k); oof[f==k]=H(**P).fit(XA[a],yA[a]).predict_proba(XA[f==k])[:,1]
pickle.dump(H(**P).fit(XA[tr],yA[tr]),open('af_model2.pkl','wb'))
np.savez('af2.npz',y=yA,g=gA,rid=rA,t=tA,base=bA,oof=oof,pc_old_cpsc=pc)
pickle.dump(recs,open('cpsc_recs.pkl','wb'))
for th in (0.5,0.85,0.9):
    for bs in ('mit','icentia','cpsc','all'):
        s=tr&((bA==bs) if bs!='all' else True); p=oof[s]>=th; yy=yA[s]==1
        print('НОВ (кръстосано) праг %.2f %-8s чувств. %5.1f  специф. %6.2f  точност %5.1f  (ПМ %d, др. %d)'%(th,bs,100*(p&yy).sum()/max(1,yy.sum()),100*((~p)&(~yy)).sum()/max(1,(~yy).sum()),100*(p&yy).sum()/max(1,p.sum()),yy.sum(),(~yy).sum()))
