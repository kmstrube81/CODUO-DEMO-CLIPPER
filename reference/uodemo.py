"""Minimal read-only CoD:UO 1.51 (.dm_3, protocol 22) demo decoder."""
import json,struct,os
T=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'tables.json')))
E,V,P,C,MODS=T['E'],T['V'],T['P'],T['C'],T['mods']
EB=[f[2] for f in E];VB=[f[2] for f in V];PB=[f[2] for f in P];CB=[f[2] for f in C]
off={f[1]:i for i,f in enumerate(E)};VS=[off[f[1]] for f in V]
EI={f[0]:i for i,f in enumerate(E)};PI={f[0]:i for i,f in enumerate(P)};CI={f[0]:i for i,f in enumerate(C)}
HUD=[32,4,0,10,10,2,2,32,4,8,8,10,10,0,32,32,16,32,16,10,0,8,10,32,16,10,10,32,32,32]
OBJ=[0,0,0,12,10,4]
L,R,S=T['huffL'],T['huffR'],T['huffS']
_c={}
def _step(n,b):
    o=bytearray()
    for i in range(8):
        n=R[n] if b>>i&1 else L[n]
        if n<0 or S[n]!=257: o.append(S[n] if n>=0 else 0); n=0
    return n,bytes(o)
def inflate(d):
    n=0;out=[]
    for b in d:
        k=n<<8|b;r=_c.get(k)
        if r is None:r=_c[k]=_step(n,b)
        n=r[0];out.append(r[1])
    return b''.join(out)
class Over(Exception):pass
class Msg:
    def __init__(s,b): s.b=b;s.rc=0;s.bit=8;s.cur=0
    def bits(s,n):
        r=0
        for i in range(n):
            if s.bit==8:
                if s.rc>=len(s.b): raise Over
                s.cur=s.b[s.rc];s.rc+=1;s.bit=0
            r|=(s.cur>>s.bit&1)<<i;s.bit+=1
        return r
    def raw(s,n):
        p=s.rc;s.rc+=n
        if s.rc>len(s.b): raise Over
        return s.b[p:s.rc]
    def byte(s): return s.raw(1)[0]
    def short(s): return struct.unpack('<h',s.raw(2))[0]
    def long(s): return struct.unpack('<i',s.raw(4))[0]
    def str(s):
        e=s.b.index(0,s.rc);r=s.b[s.rc:e];s.rc=e+1;return r.decode('latin1')
    def packed(s,n):
        n=abs(n);g=n&7;v=s.bits(g) if g else 0
        while g<n: v|=s.byte()<<g;g+=8
        return v
    def flt(s):
        if not s.bits(1): return float(s.packed(13)-4096)
        return struct.unpack('<f',s.raw(4))[0]
    def val(s,b,ps=False):
        if b==0: return s.flt() if ps or s.bits(1) else 0.0
        if b==-100: return s.short()*360/65536 if s.bits(1) else 0.0
        if ps or s.bits(1): return s.packed(b)
        return 0
def struct_delta(m,base,bits,slots=None):
    if m.bits(1): return None
    if not m.bits(1): return base
    to=list(base);lc=m.byte()
    if lc>len(bits): raise ValueError('lc %d'%lc)
    for k in range(lc):
        if m.bits(1): to[slots[k] if slots else k]=m.val(bits[k])
    return to
def entity(m,base):
    return struct_delta(m,base,VB,VS) if m.bits(1) else struct_delta(m,base,EB)
E0=[0]*60;C0=[0]*22
P0=dict(f=[0]*114,stats=[0]*6,ammo=[0]*64,clip=[0]*64,obj=[[0]*7]*16,hud=([],[]))
def groups(m,a):
    a=list(a)
    for j in range(0,64,16):
        if m.bits(1):
            k=m.short()&0xffff
            for i in range(16):
                if k>>i&1:a[i+j]=m.short()
    return a
def hud(m,old):
    out=[]
    for i in range(m.bits(6)):
        e=list(old[i]) if i<len(old) else [0]*30
        for k in range(m.bits(5)+1):
            if m.bits(1): e[k]=m.val(HUD[k])
        out.append(e)
    return out
def pstate(m,b):
    f=list(b['f']);lc=m.byte()
    if lc>114: raise ValueError('ps lc')
    for i in range(lc):
        if m.bits(1): f[i]=m.val(PB[i],True)
    st=b['stats']
    if m.bits(1):
        st=list(st);k=m.bits(6)
        for i,w in enumerate('sssbsB'):
            if k>>i&1: st[i]=m.short() if w=='s' else m.bits(6) if w=='b' else m.byte()
    am=groups(m,b['ammo']) if m.bits(1) else b['ammo']
    cl=groups(m,b['clip']);ob=b['obj']
    if m.bits(1):
        n=[]
        for o in ob:
            o=list(o);o[0]=m.bits(3)
            if m.bits(1):
                for i in range(6):
                    if m.bits(1):o[i+1]=m.val(OBJ[i])
            n.append(o)
        ob=n
    h=b['hud']
    if m.bits(1): a=hud(m,h[0]);h=(a,hud(m,h[1]))
    return dict(f=f,stats=st,ammo=am,clip=cl,obj=ob,hud=h)
class Snap: pass
class Demo:
    def __init__(s,path):
        s.d=open(path,'rb').read();s.cs={};s.base={};s.ring={}
        s.count=dict(messages=0,snapshots=0,clean=0,bad=0,missing=0);s.errors=[];s.lastcmd=-1;s.time=None
    def records(s):
        p=0
        while p+8<=len(s.d):
            q,l=struct.unpack_from('<ii',s.d,p)
            if l<0:return
            yield q,s.d[p+8:p+8+l];p+=8+l
    def events(s):
        for q,b in s.records():
            s.count['messages']+=1
            m=Msg(inflate(b[4:]))
            try:
                while 1:
                    c=m.byte()
                    if c==8: 
                        s.count['clean']+=len(m.b)-m.rc<=2;s.slack=max(getattr(s,'slack',0),len(m.b)-m.rc);break
                    if c==1: continue
                    if c==2: s.gamestate(m);yield 'gamestate',None
                    elif c==5:
                        n=m.long();t=m.str()
                        if n<=s.lastcmd: continue
                        s.lastcmd=n
                        if t.startswith('d '):
                            x=t.split(' ',2);s.cs[int(x[1])]=x[2] if len(x)>2 else ''
                        yield 'cmd',t
                    elif c==7:
                        z=s.snap(m,q)
                        if z: yield 'snap',z
                    else: raise ValueError('op %d'%c)
            except (Over,ValueError,IndexError) as e:
                s.count['bad']+=1;s.errors.append((q,repr(e)))
    def gamestate(s,m):
        s.lastcmd=m.long();s.cs={};s.base={};s.ring={}
        while 1:
            c=m.byte()
            if c==8:break
            if c==3:
                i=m.short();s.cs[i]=m.str()
            elif c==4:
                n=m.bits(10);s.base[n]=entity(m,E0)
            else: raise ValueError('gs op %d'%c)
        s.client=m.long();m.long()
    def snap(s,m,q):
        z=Snap();z.t=m.long();dn=m.byte();z.flags=m.byte();z.q=q
        o=s.ring.get(q-dn) if dn else None;miss=dn and not o
        z.ps=pstate(m,o.ps if o else P0)
        old=o.ents if o else {};z.ents=dict(old)
        while 1:
            n=m.bits(10)
            if n==1023:break
            r=entity(m,old.get(n) or s.base.get(n) or E0)
            if r is None:z.ents.pop(n,None)
            else:z.ents[n]=r
        z.cl=dict(o.cl) if o else {}
        while m.bits(1):
            n=m.bits(6);r=struct_delta(m,z.cl.get(n,C0),CB)
            if r is None:z.cl.pop(n,None)
            else:z.cl[n]=r
        if miss: s.count['missing']+=1;return None
        s.count['snapshots']+=1;s.ring[q]=z;s.ring.pop(q-64,None)
        if len(s.ring)>300:
            for k in [k for k in s.ring if k<q-64]:del s.ring[k]
        s.time=z.t;return z
def name(c):
    return struct.pack('<8I',*[c[CI['name[%d]'%i]]&0xffffffff for i in range(0,32,4)]).split(b'\0')[0].decode('latin1')
