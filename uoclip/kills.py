"""Kills seen in a demo, per map load.

The replay rule relies on one death per player per round, so it only suits
round-based gametypes such as S&D.
"""
import re
import struct

from .demo import Decoder
from .tables import CLIENT_INDEX, ENTITY_INDEX, MEANS_OF_DEATH, PLAYER_INDEX

EV_OBITUARY_ENTITY = 16 + 209   # ET_EVENTS + EV_OBITUARY
CS_WEAPONS = 7
_TYPE, _VICTIM, _ATTACKER, _PARM = (ENTITY_INDEX[n] for n in (
    "eType", "otherEntityNum", "attackerEntityNum", "eventParm"))
_NAME_SLOTS = [CLIENT_INDEX[f"name[{i}]"] for i in range(0, 32, 4)]


def player_name(client):
    data = struct.pack("<8I", *(client[i] & 0xFFFFFFFF for i in _NAME_SLOTS))
    return re.sub(r"\^\^\d\d|\^\d", "", data.split(b"\0")[0].decode("latin1"))


def _cause(parm, weapons):
    if parm & 128:
        names, index = MEANS_OF_DEATH, parm & 127
    else:
        names, index = weapons, parm - 1
    return names[index] if 0 <= index < len(names) else "unknown"


def kills(demo):
    decoder = Decoder()
    for m in demo.messages(decoder):
        if m.gamestate:
            start, round_number, seen, active = None, 0, set(), {}
            weapons = decoder.cs.get(CS_WEAPONS, "").split()
            continue
        for command in m.commands:
            if command == "n":
                round_number, seen, active = round_number + 1, set(), {}
        snap = m.snap
        if not snap:
            continue
        if start is None:
            start = snap.t
        now, pov = {}, snap.ps["f"][PLAYER_INDEX["clientNum"]]
        for n, entity in snap.ents.items():
            if entity[_TYPE] != EV_OBITUARY_ENTITY:
                continue
            victim, attacker, parm = key = entity[_VICTIM], entity[_ATTACKER], entity[_PARM]
            now[n] = key
            if active.get(n) == key:
                continue
            names = [player_name(snap.cl[c]) if c in snap.cl else None for c in (attacker, victim)]
            yield dict(map=decoder.map_index + 1, t=round((snap.t - start) / 1000, 3),
                       round=round_number, attacker=attacker, attacker_name=names[0],
                       victim=victim, victim_name=names[1], cause=_cause(parm, weapons),
                       pov=pov, on_pov=pov == attacker, recorder=decoder.client,
                       replay=key in seen)
            seen.add(key)
        active = now
