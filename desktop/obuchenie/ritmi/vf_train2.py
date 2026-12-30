import pickle,numpy as np,collections,sys
from sklearn.ensemble import HistGradientBoostingClassifier as H
A=pickle.load(open('vfdb_feat.pkl','rb')); d=np.load('vf_all.npz')
mode=sys.argv[1]   # vf | vfvt
X=[];y=[];g=[];src=[]
for rec,c,F,iv in A:
    if c!=0: continue
    n=len(F); t=np.arange(n)+2.0; cl=np.zeros(n,int)
    for a,b,nm in iv:
        if nm in('VF','VFL','VFIB','VT'): cl[(t>=a-2)&(t<b+2)]=-1; cl[(t>=a+2)&(t<b-2)]=(1 if nm!='VT' else 2)
    X.append(F);y.append(cl);g+= ['v'+rec]*n; src+=['vfdb']*n
X.append(d['X']); yy=np.where(d['c']==2,1,np.where(d['c']==1,-1,0)); y.append(yy); g+= ['r%d'%k for k in d['r']]; src+=['old']*len(yy)
X=np.vstack(X);y=np.concatenate(y);g=np.array(g);src=np.array(src)
ug=np.unique(g); rng=np.random.RandomState(1); fold={u:rng.randint(5) for u in ug}; f=np.array([fold[u] for u in g])
pos=(y==1)|((y==2) if mode=='vfvt' else False); tr=(y==0)|pos
oof=np.full(len(y),np.nan); P=dict(max_iter=150,max_depth=4,learning_rate=0.08,min_samples_leaf=40,l2_regularization=1.0,random_state=0)
for k in range(5):
    a=tr&(f!=k); m=H(**P).fit(X[a],pos[a].astype(int)); oof[f==k]=m.predict_proba(X[f==k])[:,1]
np.savez('vf_oof_%s.npz'%mode,oof=oof,y=y,g=g,src=src)
pickle.dump(H(**P).fit(X[tr],pos[tr].astype(int)),open('vf_model_%s.pkl'%mode,'wb'))
neg_old=(y==0)&(src=='old')
for far in (0.0004,0.0001):
    th=np.quantile(oof[neg_old],1-far)
    p=oof>=th
    print(mode,'при лъжливи сек %.2f%% в другите бази: праг %.3f  VF сек %.0f%%  VT сек %.0f%%  лъжливи във vfdb %.2f%%'%(100*far,th,100*p[y==1].mean(),100*p[y==2].mean(),100*p[(y==0)&(src=='vfdb')].mean()))
r=(X[:,0]<0.5)&(X[:,1]>=2)&(X[:,1]<=9)&(X[:,2]>0.45)&(X[:,3]<0.5)&(X[:,4]>150)
print('правило: VF сек %.0f%%  VT сек %.0f%%  лъжливи vfdb %.2f%%  други %.4f%%'%(100*r[y==1].mean(),100*r[y==2].mean(),100*r[(y==0)&(src=='vfdb')].mean(),100*r[neg_old].mean()))
