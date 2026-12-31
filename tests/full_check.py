"""Checks uoclip against reference/ on real demos: python tests/full_check.py [demo ...]

Every demo in the project folder is used by default. Jobs run in parallel, at low priority.
"""
import ctypes
import functools
import os
import struct
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT), str(ROOT / "reference")]

import cut as ref_cut                                                   # noqa: E402
import kills as ref_kills                                               # noqa: E402
import uocut as ref                                                     # noqa: E402
from uoclip import codec                                                # noqa: E402
from uoclip.bitstream import Reader, Writer, deflate, inflate                    # noqa: E402
from uoclip.codec import read_snapshot, write_snapshot                  # noqa: E402
from uoclip.cutter import build_clip                                    # noqa: E402
from uoclip.demo import (SVC_EOF, SVC_GAMESTATE, TRAILER, Decoder, Demo,    # noqa: E402
                         encode_gamestate)
from uoclip.rounds import rounds                                        # noqa: E402
from uoclip.kills import kills                                          # noqa: E402


def check(condition, *details):
    if not condition:                       # not assert: must survive python -O
        raise AssertionError(details)


def sections(path):
    """Each map load as a list of records (the reference assumes one map)."""
    parts = []
    for seq, payload in Demo(path).records():
        if inflate(payload[4:8])[0] == SVC_GAMESTATE:
            parts.append([])
        parts[-1].append(struct.pack("<ii", seq, len(payload)) + payload)
    return parts


def decode(path):
    """Every message decodes to the same commands, state and settings."""
    old, new = ref.Src(path), Decoder()
    count = 0
    for a, m in zip(old.step(), Demo(path).messages(new), strict=True):
        q, payload, raw, commands, z, offset = a
        count += 1
        check((q, payload, raw, commands, offset) ==
              (m.seq, m.payload, m.raw, m.commands, m.snap_offset), q)
        check((z is None) == (m.snap is None), q)
        if z:
            check((z.t, z.flags, z.ps, z.ents, z.cl) == m.snap.state(), q)
        if commands or m.gamestate:
            check((old.cs, old.lastcmd, old.client, old.tail, old.base) ==
                  (new.cs, new.last_command, new.client, new.tail, new.baselines), q)
    return f"{count} messages identical"


def _slow_read_fields(r, new, count, bits, slots=None, player=False):
    """The codec's field loop without inlining, so TraceReader sees each flag."""
    for k in range(count):
        if r.flag():
            new[slots[k] if slots else k] = r.value(bits[k], player)


class TraceReader(Reader):
    """Remembers each value read, so the message can be written back."""
    __slots__ = ("log", "depth")

    def __init__(self, buf):
        super().__init__(buf)
        self.log, self.depth = [], 0


def _traced(name):
    read = getattr(Reader, name)

    @functools.wraps(read)
    def wrapper(self, *args):
        self.depth += 1
        value = read(self, *args)
        self.depth -= 1
        if not self.depth:
            self.log.append((name, value, args))
        return value
    return wrapper


for _name in ("flag", "bits", "byte", "short", "long", "packed", "float"):
    setattr(TraceReader, _name, _traced(_name))


def reencode(path):
    """Every message is reproduced byte for byte.

    Most come straight from the decoded state. The server sometimes marks a field as
    changed when the value it sends is not; the state cannot show that, so those are
    rewritten value by value, and the state version must decode to the same state.
    """
    decoder, ring, direct, traced = Decoder(), {}, 0, 0
    for m in Demo(path).messages(decoder):
        check(deflate(m.raw) == m.payload[4:], m.seq, "huffman")
        if m.gamestate:
            ring = {}
            check(encode_gamestate(m.payload[:4], decoder) == m.payload, m.seq, "gamestate")
            direct += 1
            continue
        if m.snap is None:
            check(m.snap_offset is None, m.seq, "missing base")
            direct += 1
            continue
        snap, head = m.snap, m.raw[:m.snap_offset]
        base = ring[snap.seq - snap.delta] if snap.delta else None
        ring[snap.seq] = snap
        ring.pop(snap.seq - 64, None)
        w = Writer(head)
        write_snapshot(w, snap, decoder.baselines, base)
        w.byte(SVC_EOF)
        if w.out == m.raw:
            direct += 1
            continue
        bases = {base.seq: base} if base else {}
        r = Reader(bytes(w.out))
        r.pos = m.snap_offset + 1
        again = read_snapshot(r, snap.seq, bases, decoder.baselines)
        check(again.state() == snap.state(), m.seq, "state")
        r = TraceReader(m.raw)
        r.pos = m.snap_offset + 1
        with mock.patch.object(codec, "_read_fields", _slow_read_fields):
            again = read_snapshot(r, snap.seq, bases, decoder.baselines)
        check(again.state() == snap.state(), m.seq, "trace state")
        w = Writer(m.raw[:m.snap_offset + 1])
        for name, value, args in r.log:
            getattr(w, name)(value, *args)
        w.byte(SVC_EOF)
        check(w.out == m.raw, m.seq, "trace")
        traced += 1
    return f"{direct + traced} messages byte-identical ({direct} from state, {traced} by value)"


def kill_list(path):
    """Each map gives the reference's kill list."""
    new = list(kills(Demo(path)))
    parts = sections(path)
    with tempfile.TemporaryDirectory() as folder:
        for number, data in enumerate(parts, 1):
            part = Path(folder, "part.dm_3")
            part.write_bytes(b"".join(data) + TRAILER)
            mine = [{k: v for k, v in x.items() if k != "map"} for x in new if x["map"] == number]
            check(mine == list(ref_kills.kills(str(part))), number)
    live = [x for x in new if not x["replay"]]
    return (f"{len(new)} identical on {len(parts)} map(s): {len(live)} live, "
            f"{sum(x['on_pov'] for x in live)} on screen, {len(new) - len(live)} replays")


def round_state(path):
    """Whoever dies was counted alive, and a team's last death leaves nobody."""
    checked = total = 0
    for r in rounds(Demo(path)):
        total += 1
        check(r.result in (None, "SD_ROUNDDRAW") or r.winner in (1, 2), r.map, r.number, "winner")
        if r.number and r.result:
            for k in r.live:
                check(any(k.victim in alive for alive in k.alive.values()), r.map, r.number, k.t)
        if r.number and r.result in ("SD_ALLIESHAVEBEENELIMINATED", "SD_AXISHAVEBEENELIMINATED"):
            last = [k for k in r.live if k.t <= r.result_time][-1]
            check(last.alive[3 - r.winner] == {last.victim}, r.map, r.number, "last alive")
            check(r.result_time - last.t < 0.2, r.map, r.number, "last kill time")
            checked += 1
    return f"{checked} eliminations consistent, of {total} rounds"


def clip(path, number, length, part):
    """A clip from the start, middle or end of a map is byte-identical to the reference's and passes its verifier."""
    data = sections(path)[number - 1]
    start, end = {"start": (0, 10), "middle": (length / 2, length / 2 + 15),
                  "end": (max(0, length - 12), length + 60)}[part]
    with tempfile.TemporaryDirectory() as folder:
        source, out = str(Path(folder, "in.dm_3")), str(Path(folder, "out.dm_3"))
        if part == "start":
            data = data[:1000]              # plenty, and the reference verifier reads it all
        Path(source).write_bytes(b"".join(data) + TRAILER)
        span = ref_cut.cut(source, out, start, end)
        mine, result = build_clip(Demo(path), start, end, number)
        check(mine == Path(out).read_bytes(), number, start, end)
        if part == "start":
            check(ref_cut.verify(source, out, *span) == result.snapshots)
    return f"map {number} {part}: identical, {result.snapshots} snapshots"


def yield_to_other_programs():
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass.argtypes = ctypes.c_void_p, ctypes.c_uint32
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x40)      # IDLE_PRIORITY_CLASS
    else:
        os.nice(19)


def run(job):
    kind, path, args = job
    begin = time.perf_counter()
    return kind(path, *args), time.perf_counter() - begin


def main():
    paths = sys.argv[1:] or [str(p) for p in sorted(ROOT.glob("*.dm_3"))]
    if not paths:
        print("No demos found.")
        return 1
    jobs = [(kind, p, ()) for p in paths for kind in (reencode, decode, kill_list, round_state)]
    jobs += [(clip, p, (s.number, s.seconds, part)) for p in paths for s in Demo(p).maps()
             for part in ("start", "middle", "end")]
    jobs.sort(key=lambda j: -os.path.getsize(j[1]))         # longest first
    failed = 0
    workers = max(1, (os.cpu_count() or 2) - 1)
    with ProcessPoolExecutor(workers, initializer=yield_to_other_programs) as pool:
        waiting = {pool.submit(run, j): j for j in jobs}
        for future in as_completed(waiting):
            kind, path, _ = waiting[future]
            label = f"{Path(path).name:26} {kind.__name__:10}"
            try:
                text, seconds = future.result()
                print(f"ok    {label} {text}  [{seconds:.0f}s]", flush=True)
            except Exception as e:
                failed += 1
                print(f"FAIL  {label} {type(e).__name__}: {str(e)[:300]}", flush=True)
    print(f"{len(jobs) - failed} of {len(jobs)} checks passed")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
