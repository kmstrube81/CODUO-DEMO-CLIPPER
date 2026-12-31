"""Cut a CoD:UO 1.51 .dm_3 demo. Reads the source, never modifies it."""
import struct
from uodemo import *
CODE={}
def _w(n,p):
    if S[n]!=257: CODE[S[n]]=p;return
    if L[n]>=0:_w(L[n],p+[0])
    if R[n]>=0:_w(R[n],p+[1])
_w(0,[])
CI2={k:(sum(b<<i for i,b in enumerate(v)),len(v)) for k,v in CODE.items() if k<256}
def deflate(d):
    a=n=0;o=bytearray()
    for b in d:
        c,l=CI2[b];a|=c<<n;n+=l
        while n>=8:o.append(a&255);a>>=8;n-=8
    if n:o.append(a&255)
    return bytes(o)
class W:
    def __init__(s):s.o=bytearray();s.bit=8;s.at=0
    def bits(s,v,n):
        for i in range(n):
            if s.bit==8:s.at=len(s.o);s.o.append(0);s.bit=0
            s.o[s.at]|=(v>>i&1)<<s.bit;s.bit+=1
    def byte(s,v):s.o.append(v&255)
    def short(s,v):s.o+=struct.pack('<H',v&0xffff)
    def long(s,v):s.o+=struct.pack('<I',v&0xffffffff)
    def packed(s,v,n):
        n=abs(n);g=n&7
        if g:s.bits(v,g)
        while g<n:s.byte(v>>g);g+=8
    def flt(s,v):
        if v==int(v) and -4096<=v<4096:s.bits(0,1);s.packed(int(v)+4096,13)
        else:s.bits(1,1);s.o+=struct.pack('<f',v)
    def val(s,v,b,ps=False):
        if b==0:
            if not ps:
                s.bits(v!=0,1)
                if v==0:return
            s.flt(v)
        elif b==-100:
            s.bits(v!=0,1)
            if v!=0:s.short(round(v*65536/360))
        else:
            if not ps:
                s.bits(v!=0,1)
                if v==0:return
            s.packed(v,b)
def wstruct(w,a,b,bits,slots=None):
    w.bits(0,1);sl=slots or range(len(bits));ch=[a[i]!=b[i] for i in sl]
    if not any(ch):w.bits(0,1);return
    w.bits(1,1);lc=max(i for i,c in enumerate(ch) if c)+1;w.byte(lc)
    for k in range(lc):
        w.bits(ch[k],1)
        if ch[k]:w.val(b[sl[k]],bits[k])
def went(w,a,b):
    v=b[EI['eType']]==12;w.bits(v,1);wstruct(w,a,b,VB if v else EB,VS if v else None)
def wgroups(w,a):
    for j in range(0,64,16):
        k=sum(1<<i for i in range(16) if a[i+j]);w.bits(k!=0,1)
        if k:
            w.short(k)
            for i in range(16):
                if a[i+j]:w.short(a[i+j])
def whud(w,h):
    w.bits(len(h),6)
    for e in h:
        last=max([i for i in range(30) if e[i]!=0] or [0]);w.bits(last,5)
        for k in range(last+1):
            w.bits(e[k]!=0,1)
            if e[k]!=0:w.val(e[k],HUD[k])
def wps(w,p):
    f=p['f'];lc=max([i+1 for i in range(114) if f[i]!=0] or [0]);w.byte(lc)
    for i in range(lc):
        w.bits(f[i]!=0,1)
        if f[i]!=0:w.val(f[i],PB[i],True)
    st=p['stats'];k=sum(1<<i for i in range(6) if st[i]);w.bits(k!=0,1)
    if k:
        w.bits(k,6)
        for i,c in enumerate('sssbsB'):
            if st[i]:
                if c=='s':w.short(st[i])
                elif c=='b':w.bits(st[i],6)
                else:w.byte(st[i])
    w.bits(any(p['ammo']),1)
    if any(p['ammo']):wgroups(w,p['ammo'])
    wgroups(w,p['clip'])
    g=any(any(o) for o in p['obj']);w.bits(g,1)
    if g:
        for o in p['obj']:
            w.bits(o[0],3);c=any(o[1:]);w.bits(c,1)
            if c:
                for i in range(6):
                    w.bits(o[i+1]!=0,1)
                    if o[i+1]!=0:w.val(o[i+1],OBJ[i])
    g=bool(p['hud'][0] or p['hud'][1]);w.bits(g,1)
    if g:whud(w,p['hud'][0]);whud(w,p['hud'][1])
def wsnap(w,z,base):
    "full (non-delta) snapshot op"
    w.byte(7);w.long(z.t);w.byte(0);w.byte(z.flags);wps(w,z.ps)
    for n in sorted(z.ents):w.bits(n,10);went(w,base.get(n,E0),z.ents[n])
    w.bits(1023,10)
    for n in sorted(z.cl):w.bits(1,1);w.bits(n,6);wstruct(w,C0,z.cl[n],CB)
    w.bits(0,1)
def gamestate(ack,seq,cs,tail):
    w=W();w.byte(2);w.long(seq)
    for i in sorted(cs):
        if cs[i]:w.byte(3);w.short(i);w.o+=cs[i].encode('latin1')+b'\0'
    return struct.pack('<I',ack)+deflate(bytes(w.o)+tail)
class Src(Demo):
    """steps record by record, tracking everything a cut needs"""
    big=''
    def step(s):
        for q,b in s.records():
            raw=inflate(b[4:]);m=Msg(raw);m2=[];z=None;sp=None
            while 1:
                c=m.byte()
                if c==8:break
                if c==2:
                    s.gamestate(m);p=5
                    while raw[p]==3:p=raw.index(0,p+3)+1
                    s.tail=raw[p:]
                elif c==5:
                    n=m.long();t=m.str()
                    if n<=s.lastcmd:continue
                    s.lastcmd=n;m2.append(t);a=t.split(' ',2)
                    if a[0]=='d':s.cs[int(a[1])]=a[2] if len(a)>2 else ''
                    elif a[0]=='x':s.big=a[2]
                    elif a[0]=='y':s.big+=a[2]
                    elif a[0]=='z':s.cs[int(a[1])]=s.big+a[2]
                elif c==7:sp=m.rc-1;z=s.snap(m,q)
                else:raise ValueError(c)
            yield q,b,raw,m2,z,sp
