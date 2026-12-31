"""python kills.py demo.dm_3   Live kills and final-killcam replays, one JSON object per line.
Only tested on round-based S&D. Replay detection relies on one death per player per round,
so respawn gametypes need a different rule."""
import sys,json,re
from uodemo import *
def kills(path):
    d=Demo(path);t0=None;rnd=0;seen=set();fired={};weapons=[]
    for k,v in d.events():
        if k=='gamestate':weapons=d.cs[7].split()
        elif k=='cmd':
            if v=='n':rnd+=1;seen=set();fired={}         # map_restart = new round
        else:
            if t0 is None:t0=v.t
            now={};pov=v.ps['f'][PI['clientNum']]
            nm=lambda c:re.sub(r'\^\^\d\d|\^\d','',name(v.cl[c])) if c in v.cl else None
            for n,e in v.ents.items():
                if e[EI['eType']]!=16+209:continue        # ET_EVENTS + EV_OBITUARY
                vi,a,p=key=(e[EI['otherEntityNum']],e[EI['attackerEntityNum']],e[EI['eventParm']]);now[n]=key
                if fired.get(n)==key:continue
                yield dict(t=round((v.t-t0)/1000,3),round=rnd,attacker=a,attacker_name=nm(a),victim=vi,victim_name=nm(vi),
                    cause=MODS[p&127] if p&128 else weapons[p-1],pov=pov,on_pov=pov==a,recorder=d.client,replay=key in seen)
                seen.add(key)
            fired=now
if __name__=='__main__':
    for x in kills(sys.argv[1]):print(json.dumps(x))
