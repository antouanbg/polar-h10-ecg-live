import numpy as np, os, sys, pickle, collections
sys.path.insert(0, os.path.expanduser('~/mnt/app/polar'))
D = os.path.expanduser('~/mnt/.polar-h10-validation')
def rhythms(path):
    b=np.fromfile(path,dtype=np.uint8); t=0; out=[]; i=0
    while i+1<len(b):
        w=int(b[i])|(int(b[i+1])<<8); i+=2; code=w>>10; d_=w&0x3FF
        if code==0 and d_==0: break
        if code==59:
            v=(int(b[i+1])<<24|int(b[i])<<16|int(b[i+3])<<8|int(b[i+2])); i+=4; t+= v-(1<<32) if v>=(1<<31) else v
        elif code in (60,61,62): pass
        elif code==63:
            s=bytes(b[i:i+d_]).split(b'\0')[0].decode('latin1'); i+=d_+(d_&1); out.append((t,s))
        else: t+=d_
    return out
def intervals(path, fs, dur):
    """[(t0,t1,name)] от ритъмните бележки; '(X' започва, ')' или следваща '(' свършва."""
    out=[]; cur=None
    for t,s in rhythms(path):
        if not s or s[0] not in '()': continue
        if cur: out.append((cur[0], t/fs, cur[1])); cur=None
        if s.startswith('(') and len(s)>1: cur=(t/fs, s[1:].rstrip(')'))
    if cur: out.append((cur[0], dur, cur[1]))
    return out
DBDIR={'mit':'mitdb','mitdb':'mitdb','ds1':'mitdb','ds2':'mitdb','incart':'incartdb','incartdb':'incartdb','icentia':'icentia11k'}
