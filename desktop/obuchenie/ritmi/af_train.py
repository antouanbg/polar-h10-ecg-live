import numpy as np, pickle, collections
from sklearn.ensemble import HistGradientBoostingClassifier as H
from sklearn.model_selection import GroupKFold
d=np.load('af.npz'); X=d['X']; y=d['y']; g=d['g']; rid=d['rid']; base=d['base']; t=d['t']
tr=(y>=0)
oof=np.full(len(y),np.nan)
P=dict(max_iter=120,max_depth=4,learning_rate=0.08,min_samples_leaf=60,l2_regularization=1.0,class_weight='balanced',random_state=0)
gk=GroupKFold(5)
for a,b in gk.split(X,y,g):
    a2=a[tr[a]]; mdl=H(**P).fit(X[a2],y[a2]); oof[b]=mdl.predict_proba(X[b])[:,1]
np.save('af_oof.npy',oof)
for th in (0.5,0.7,0.85,0.95):
    for bs in ('mit','incart','icentia','all'):
        s=tr&((base==bs) if bs!='all' else True); p=oof[s]>=th; yy=y[s]==1
        tp=(p&yy).sum(); print('th %.2f %-8s sens %5.1f  spec %6.2f  ppv %5.1f  (AF %d, др. %d)'%(th,bs,100*tp/max(1,yy.sum()),100*((~p)&(~yy)).sum()/max(1,(~yy).sum()),100*tp/max(1,p.sum()),yy.sum(),(~yy).sum()))
print('AFL прозорци като AF при 0.85: %.1f%%'%(100*np.mean(oof[y==-2]>=0.85)))
mdl=H(**P).fit(X[tr],y[tr]); pickle.dump(mdl,open('af_model.pkl','wb'))
