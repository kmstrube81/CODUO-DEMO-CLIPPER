"""Reading and writing the delta-compressed structures inside a snapshot."""
from .errors import DemoError
from .tables import (CLIENT_BITS, EMPTY_CLIENT, EMPTY_ENTITY, EMPTY_HUD, EMPTY_PLAYER,
                     ENTITY_BITS, ENTITY_INDEX, ET_VEHICLE, HUD_BITS, OBJECTIVE_BITS,
                     PLAYER_BITS, STAT_KINDS, VEHICLE_BITS, VEHICLE_SLOTS)

SVC_SNAPSHOT = 7
END_OF_ENTITIES = 1023
_E_TYPE = ENTITY_INDEX["eType"]


class Snapshot:
    __slots__ = ("t", "seq", "delta", "flags", "ps", "ents", "cl")

    def state(self):
        return self.t, self.flags, self.ps, self.ents, self.cl


# ---- reading -------------------------------------------------------------

def _read_fields(r, new, count, bits, slots=None, player=False):
    """Updates the changed fields of `new`. Hot loop, so the flag bits are read inline."""
    bit, cur = r.bit, r.cur
    for k in range(count):
        if bit == 8:
            cur, bit = r.byte(), 0
        if cur >> bit & 1:
            r.bit, r.cur = bit + 1, cur
            new[slots[k] if slots else k] = r.value(bits[k], player)
            bit, cur = r.bit, r.cur
        else:
            bit += 1
    r.bit, r.cur = bit, cur


def _read_struct(r, base, bits, slots=None):
    """Returns the new struct, or None if it was removed."""
    if r.flag():
        return None
    if not r.flag():
        return base
    count = r.byte()
    if count > len(bits):
        raise DemoError("too many fields in a delta")
    new = list(base)
    _read_fields(r, new, count, bits, slots)
    return new


def read_entity(r, base):
    if r.flag():
        return _read_struct(r, base, VEHICLE_BITS, VEHICLE_SLOTS)
    return _read_struct(r, base, ENTITY_BITS)


def _read_groups(r, old):
    new = list(old)
    for start in range(0, 64, 16):
        if r.flag():
            mask = r.short() & 0xFFFF
            for i in range(16):
                if mask >> i & 1:
                    new[start + i] = r.short()
    return new


def _read_hud(r, old):
    new = []
    for i in range(r.bits(6)):
        elem = list(old[i]) if i < len(old) else list(EMPTY_HUD)
        count = r.bits(5) + 1
        if count > len(HUD_BITS):
            raise DemoError("too many HUD fields")
        for k in range(count):
            if r.flag():
                elem[k] = r.value(HUD_BITS[k])
        new.append(elem)
    return new


def _read_player(r, base):
    count = r.byte()
    if count > len(PLAYER_BITS):
        raise DemoError("too many player fields")
    fields = list(base["f"])
    _read_fields(r, fields, count, PLAYER_BITS, player=True)
    stats = base["stats"]
    if r.flag():
        stats = list(stats)
        mask = r.bits(6)
        for i, kind in enumerate(STAT_KINDS):
            if mask >> i & 1:
                stats[i] = r.short() if kind == "s" else r.bits(6) if kind == "b" else r.byte()
    ammo = _read_groups(r, base["ammo"]) if r.flag() else base["ammo"]
    clip = _read_groups(r, base["clip"])
    objectives = base["obj"]
    if r.flag():
        changed = []
        for obj in objectives:
            obj = list(obj)
            obj[0] = r.bits(3)
            if r.flag():
                for i, bits in enumerate(OBJECTIVE_BITS):
                    if r.flag():
                        obj[i + 1] = r.value(bits)
            changed.append(obj)
        objectives = changed
    hud = base["hud"]
    if r.flag():
        first = _read_hud(r, hud[0])
        hud = (first, _read_hud(r, hud[1]))
    return dict(f=fields, stats=stats, ammo=ammo, clip=clip, obj=objectives, hud=hud)


def read_snapshot(r, seq, ring, baselines):
    """Reads after the opcode. Returns None if the delta base is unavailable."""
    s = Snapshot()
    s.seq, s.t, s.delta, s.flags = seq, r.long(), r.byte(), r.byte()
    base = ring.get(seq - s.delta) if s.delta else None
    s.ps = _read_player(r, base.ps if base else EMPTY_PLAYER)
    old = base.ents if base else {}
    s.ents = dict(old)
    while (n := r.bits(10)) != END_OF_ENTITIES:
        entity = read_entity(r, old.get(n) or baselines.get(n) or EMPTY_ENTITY)
        if entity is None:
            s.ents.pop(n, None)
        else:
            s.ents[n] = entity
    s.cl = dict(base.cl) if base else {}
    while r.flag():
        n = r.bits(6)
        client = _read_struct(r, s.cl.get(n, EMPTY_CLIENT), CLIENT_BITS)
        if client is None:
            s.cl.pop(n, None)
        else:
            s.cl[n] = client
    return None if s.delta and base is None else s


# ---- writing -------------------------------------------------------------

def _write_struct(w, old, new, bits, slots=None):
    w.flag(0)
    slots = slots or range(len(bits))
    changed = [old[i] != new[i] for i in slots]
    if not any(changed):
        w.flag(0)
        return
    w.flag(1)
    count = max(i for i, c in enumerate(changed) if c) + 1
    w.byte(count)
    for k in range(count):
        w.flag(changed[k])
        if changed[k]:
            w.value(new[slots[k]], bits[k])


def write_entity(w, old, new):
    vehicle = new[_E_TYPE] == ET_VEHICLE
    w.flag(vehicle)
    if vehicle:
        _write_struct(w, old, new, VEHICLE_BITS, VEHICLE_SLOTS)
    else:
        _write_struct(w, old, new, ENTITY_BITS)


def _write_groups(w, old, new):
    for start in range(0, 64, 16):
        mask = sum(1 << i for i in range(16) if old[start + i] != new[start + i])
        w.flag(mask)
        if mask:
            w.short(mask)
            for i in range(16):
                if mask >> i & 1:
                    w.short(new[start + i])


def _write_hud(w, old, new):
    w.bits(len(new), 6)
    for i, elem in enumerate(new):
        base = old[i] if i < len(old) else EMPTY_HUD
        last = max((k for k in range(len(elem)) if elem[k] != base[k]), default=0)
        w.bits(last, 5)
        for k in range(last + 1):
            w.flag(elem[k] != base[k])
            if elem[k] != base[k]:
                w.value(elem[k], HUD_BITS[k])


def _write_player(w, old, new):
    a, b = old["f"], new["f"]
    count = max((i + 1 for i in range(len(b)) if a[i] != b[i]), default=0)
    w.byte(count)
    for i in range(count):
        w.flag(a[i] != b[i])
        if a[i] != b[i]:
            w.value(b[i], PLAYER_BITS[i], True)
    a, b = old["stats"], new["stats"]
    mask = sum(1 << i for i in range(6) if a[i] != b[i])
    w.flag(mask)
    if mask:
        w.bits(mask, 6)
        for i, kind in enumerate(STAT_KINDS):
            if mask >> i & 1:
                if kind == "s":
                    w.short(b[i])
                elif kind == "b":
                    w.bits(b[i], 6)
                else:
                    w.byte(b[i])
    changed = old["ammo"] != new["ammo"]
    w.flag(changed)
    if changed:
        _write_groups(w, old["ammo"], new["ammo"])
    _write_groups(w, old["clip"], new["clip"])
    changed = old["obj"] != new["obj"]
    w.flag(changed)
    if changed:
        for a, b in zip(old["obj"], new["obj"]):
            w.bits(b[0], 3)
            w.flag(a[1:] != b[1:])
            if a[1:] != b[1:]:
                for i, bits in enumerate(OBJECTIVE_BITS, 1):
                    w.flag(a[i] != b[i])
                    if a[i] != b[i]:
                        w.value(b[i], bits)
    changed = old["hud"] != new["hud"]
    w.flag(changed)
    if changed:
        _write_hud(w, old["hud"][0], new["hud"][0])
        _write_hud(w, old["hud"][1], new["hud"][1])


def write_snapshot(w, snap, baselines, base=None):
    """Writes opcode and snapshot: whole by default, or as a delta from `base`."""
    w.byte(SVC_SNAPSHOT)
    w.long(snap.t)
    w.byte(snap.seq - base.seq if base else 0)
    w.byte(snap.flags)
    _write_player(w, base.ps if base else EMPTY_PLAYER, snap.ps)
    old = base.ents if base else {}
    for n in sorted(old.keys() | snap.ents.keys()):
        entity = snap.ents.get(n)
        if entity is None:
            w.bits(n, 10)
            w.flag(old[n][_E_TYPE] == ET_VEHICLE)
            w.flag(1)
        elif n not in old:
            w.bits(n, 10)
            write_entity(w, baselines.get(n, EMPTY_ENTITY), entity)
        elif old[n] != entity:
            w.bits(n, 10)
            write_entity(w, old[n], entity)
    w.bits(END_OF_ENTITIES, 10)
    old = base.cl if base else {}
    for n in sorted(old.keys() | snap.cl.keys()):
        client = snap.cl.get(n)
        if client is not None and n in old and old[n] == client:
            continue
        w.flag(1)
        w.bits(n, 6)
        if client is None:
            w.flag(1)
        else:
            _write_struct(w, old.get(n, EMPTY_CLIENT), client, CLIENT_BITS)
    w.flag(0)
