"""Cuts a clip out of a demo and checks it against the source."""
import math
import os
import struct
import tempfile
from dataclasses import dataclass

from .bitstream import Writer, deflate
from .codec import write_snapshot
from .demo import MAX_RECORD, SVC_EOF, TRAILER, Decoder, Demo, encode_gamestate
from .errors import CutError, DemoError


@dataclass
class CutResult:
    map: int
    snapshots: int
    first_time: int             # server milliseconds
    last_time: int

    @property
    def seconds(self):
        return (self.last_time - self.first_time) / 1000


class _ClipBuilder:
    """Collects records, decoding each one back to compare it with the source."""

    def __init__(self, source):
        self.source, self.check = source, Decoder()
        self.out = bytearray()
        self.snapshots, self._cs_seen = 0, None

    def add(self, seq, payload, snap=None):
        if len(payload) > MAX_RECORD:
            raise CutError(f"message {seq} is too large for the game to play")
        try:
            decoded = self.check.feed(seq, payload)
        except DemoError as e:
            raise CutError(f"clip failed verification at message {seq}: {e}") from e
        if snap:
            if decoded.snap is None or decoded.snap.state() != snap.state():
                raise CutError(f"clip failed verification at snapshot {seq}")
            seen = self.source.cs_version, self.check.cs_version
            if seen != self._cs_seen:
                if _non_empty(self.source.cs) != _non_empty(self.check.cs):
                    raise CutError(f"clip has wrong game settings at snapshot {seq}")
                self._cs_seen = seen
            self.snapshots += 1
        self.out += struct.pack("<ii", seq, len(payload)) + payload


def _non_empty(cs):
    return {k: v for k, v in cs.items() if v}


def _choose_map(demo, number):
    if number is None:
        if demo.has_several_maps():
            sections = demo.maps()
            names = ", ".join(f"{s.number} = {s.map}" for s in sections)
            raise CutError(f"this demo has {len(sections)} maps; choose one ({names})")
        return 1
    if number < 1:
        raise CutError("map numbers start at 1")
    return number


def _messages_from_map(demo, number):
    """(decoder, message) for one map load only. Earlier maps are just skimmed."""
    decoder = Decoder(snapshots=False)
    for m in demo.messages(decoder):
        current = decoder.map_index + 1
        if current > number:
            return
        if m.gamestate:
            decoder.snapshots = current == number
        if current == number:
            yield decoder, m
    if decoder.map_index + 1 < number:
        raise CutError(f"there is no map {number}; this demo has {decoder.map_index + 1}")


def build_clip(demo, start, end, map_number=None):
    """Returns (file bytes, CutResult). Times are seconds from the map's first snapshot."""
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        raise CutError("start must be 0 or more, and before end")
    number = _choose_map(demo, map_number)
    clip = first_time = first_seq = last_time = None
    waiting = []                # messages without a frame, kept only if a frame follows
    for source, m in _messages_from_map(demo, number):
        snap = m.snap
        if snap is None:
            # Nothing to show, but later frames may rely on its commands.
            payload = m.payload
            if m.missing_base:
                payload = payload[:4] + deflate(m.raw[:m.snap_offset] + bytes([SVC_EOF]))
            if clip:
                waiting.append((m.seq, payload))
            continue
        if first_time is None:
            first_time = snap.t
        elapsed = (snap.t - first_time) / 1000
        if elapsed < start:
            continue
        if elapsed > end:
            break
        payload, head = m.payload, m.raw[:m.snap_offset]
        whole = bool(snap.delta) and clip is not None and snap.seq - snap.delta < first_seq
        if clip is None:
            clip, first_seq, clip_start = _ClipBuilder(source), m.seq, snap.t
            clip.add(m.seq - 1, encode_gamestate(m.payload[:4], source))
            head, whole = b"", True             # its commands are in the gamestate
        if whole:
            w = Writer(head)
            write_snapshot(w, snap, source.baselines)
            w.byte(SVC_EOF)
            payload = m.payload[:4] + deflate(w.out)
        for item in waiting:
            clip.add(*item)
        waiting.clear()
        clip.add(m.seq, payload, snap)
        last_time = snap.t
    if clip is None:
        raise CutError("there is nothing in that time range")
    return bytes(clip.out) + TRAILER, CutResult(number, clip.snapshots, clip_start, last_time)


def cut(source, output, start, end, map_number=None, overwrite=False):
    """Writes a verified clip. The source is never modified."""
    source, output = os.fspath(source), os.fspath(output)
    if os.path.exists(output):
        if os.path.exists(source) and os.path.samefile(source, output):
            raise CutError("the output is the source demo; choose another name")
        if not overwrite:
            raise CutError("the output file already exists")
    data, result = build_clip(Demo(source), start, end, map_number)
    temporary = None
    try:
        handle, temporary = tempfile.mkstemp(".tmp", "uoclip-", os.path.dirname(output) or ".")
        with os.fdopen(handle, "wb") as f:
            f.write(data)
        with open(temporary, "rb") as f:
            if f.read() != data:
                raise CutError("the clip was not written correctly")
        os.replace(temporary, output)
        temporary = None
    except OSError as e:
        raise CutError(f"cannot write clip: {e.strerror}") from e
    finally:
        if temporary:
            os.unlink(temporary)
    return result
