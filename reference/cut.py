"""python cut.py source.dm_3 out.dm_3 START_S END_S   (seconds from first snapshot)
Cuts anywhere, then verifies every snapshot against the source."""
import sys
from uocut import *
def cut(src,out,start,end):
    d=Src(src);recs=[];q0=t0=None
    for q,b,raw,cmds,z,sp in d.step():          # sp = offset of the svc_snapshot op
        if not z:continue
        if t0 is None:t0=z.t
        t=(z.t-t0)/1000
        if t<start:continue
        if t>end:break
        dn=raw[sp+5]
        first=q0 is None
        if first:
            q0=q;recs.append((q-1,gamestate(struct.unpack('<I',b[:4])[0],d.lastcmd,d.cs,d.tail)))
            head=b''                            # its commands are already in the gamestate
        else:head=raw[:sp]
        if first or (dn and q-dn<q0):       # delta base is before the cut: send it whole
            w=W();w.o+=head;wsnap(w,z,d.base);w.byte(8);b=b[:4]+deflate(bytes(w.o))
        recs.append((q,b))
    if q0 is None:raise SystemExit('nothing in that range')
    with open(out,'wb') as f:
        for q,b in recs:f.write(struct.pack('<ii',q,len(b))+b)
        f.write(b'\xff'*8)
    return q0,recs[-1][0]
def verify(src,out,q0,q1):
    ref={};a=Src(src)
    for q,b,raw,c,z,sp in a.step():
        if z and q0<=q<=q1:ref[q]=(z,{k:v for k,v in a.cs.items() if v})
    c=Src(out);n=0
    for q,b,raw,_,z,sp in c.step():
        if not z:continue
        r,cs=ref[q];n+=1
        assert (r.t,r.ps,r.ents,r.cl)==(z.t,z.ps,z.ents,z.cl),q
        assert cs=={k:v for k,v in c.cs.items() if v},q
    assert n==len(ref) and not c.count['missing'];return n
if __name__=='__main__':
    s,o=sys.argv[1:3];r=cut(s,o,float(sys.argv[3]),float(sys.argv[4]));print('verified',verify(s,o,*r),'snapshots')
