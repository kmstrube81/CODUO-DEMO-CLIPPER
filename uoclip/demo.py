"""Demo files: records, server messages, and the maps a recording spans."""
import struct
from dataclasses import dataclass

from .bitstream import Reader, deflate, inflate
from .codec import SVC_SNAPSHOT, Snapshot, read_entity, read_snapshot
from .errors import DemoError
from .tables import EMPTY_ENTITY

SVC_NOP, SVC_GAMESTATE, SVC_CONFIGSTRING, SVC_BASELINE = 1, 2, 3, 4
SVC_COMMAND, SVC_DOWNLOAD, SVC_EOF = 5, 6, 8
PROTOCOL = "22"
TRAILER = b"\xff" * 8

MAX_RECORD = 32768              # the game exits with an error on anything longer
# Limits for untrusted files.
MAX_CONFIGSTRINGS = 2048
MAX_BIG_STRING = 1 << 16
HISTORY = 64                    # snapshots kept as possible delta bases


def parse_info(text):
    """Turns \\key\\value\\key\\value into a dict."""
    parts = text.split("\\")[1:]
    return dict(zip(parts[::2], parts[1::2]))


class Message:
    """One decoded record."""
    __slots__ = ("seq", "payload", "raw", "commands", "snap", "snap_offset", "gamestate",
                 "missing_base")


class Decoder:
    """Decodes messages in order. With snapshots=False only their time is read."""

    def __init__(self, snapshots=True):
        self.snapshots = snapshots
        self.map_index = -1
        self._reset()

    def _reset(self):
        self.cs, self.baselines, self.ring = {}, {}, {}
        self.last_command, self.client, self.tail, self._big = -1, None, b"", ""
        self.cs_version = 0

    def feed(self, seq, payload):
        if len(payload) < 5:
            raise DemoError("message is too short")
        if seq < 1:
            raise DemoError("invalid sequence number")
        m = Message()
        m.seq, m.payload, m.raw = seq, payload, inflate(payload[4:])
        m.commands, m.snap, m.snap_offset = [], None, None
        m.gamestate = m.missing_base = False
        r, downloads = Reader(m.raw), []
        while (op := r.byte()) != SVC_EOF:
            if op == SVC_NOP:
                continue
            if m.gamestate or m.snap_offset is not None:
                raise DemoError("unexpected data after a gamestate or snapshot")
            if op == SVC_GAMESTATE:
                self._gamestate(r)
                m.gamestate = True
            elif self.map_index < 0:
                raise DemoError("does not start with a gamestate; not a complete demo")
            elif op == SVC_COMMAND:
                number, text = r.long(), r.string()
                if number > self.last_command:
                    self.last_command = number
                    self._command(text)
                    m.commands.append(text)
            elif op == SVC_SNAPSHOT:
                m.snap_offset = r.pos - 1
                if not self.snapshots:
                    m.snap = Snapshot()
                    m.snap.seq, m.snap.t = seq, r.long()
                    break
                m.snap = read_snapshot(r, seq, self.ring, self.baselines)
                m.missing_base = m.snap is None
                if m.snap:
                    self.ring[seq] = m.snap
                    for old in [k for k in self.ring if not seq - HISTORY < k <= seq]:
                        del self.ring[old]
            elif op == SVC_DOWNLOAD:
                start = r.pos - 1
                self._skip_download(r)
                downloads.append((start, r.pos))
            else:
                raise DemoError(f"unknown message type {op}")
        if downloads:
            self._remove(m, downloads)
        return m

    @staticmethod
    def _remove(m, spans):
        """Takes downloads out of a message, so a clip can never make the game fetch a file."""
        kept, at = [], 0
        for start, end in spans:
            kept.append(m.raw[at:start])
            at = end
        kept.append(m.raw[at:])
        m.raw = b"".join(kept)
        m.payload = m.payload[:4] + deflate(m.raw)
        if m.snap_offset is not None:               # downloads come before the snapshot
            m.snap_offset -= sum(end - start for start, end in spans)

    @staticmethod
    def _skip_download(r):
        """The server telling the game to fetch a missing map or mod from a web address."""
        if r.short() != -1:
            raise DemoError("a file download from the game server is not supported")
        r.string()                                  # address
        r.long()                                    # size
        r.long()                                    # 1 = disconnect while downloading

    def _set_cs(self, index, text):
        if not 0 <= index < MAX_CONFIGSTRINGS:
            raise DemoError("configstring number out of range")
        self.cs[index] = text
        self.cs_version += 1

    def _gamestate(self, r):
        self._reset()
        self.map_index += 1
        self.last_command = r.long()
        start = r.pos
        while (op := r.byte()) != SVC_EOF:
            if op == SVC_CONFIGSTRING:
                if self.baselines:
                    raise DemoError("unsupported gamestate layout")
                index = r.short()
                self._set_cs(index, r.string())
                start = r.pos
            elif op == SVC_BASELINE:
                n = r.bits(10)
                entity = read_entity(r, EMPTY_ENTITY)
                if entity is None:
                    raise DemoError("invalid entity baseline")
                self.baselines[n] = entity
            else:
                raise DemoError(f"unknown gamestate entry {op}")
        self.client = r.long()
        r.long()                                    # pak checksum feed
        self.tail = bytes(r.buf[start:])            # baselines onward, reused by cuts
        protocol = parse_info(self.cs.get(0, "")).get("protocol")
        if protocol != PROTOCOL:
            raise DemoError(f"network protocol {protocol!r:.20} is not supported "
                            f"(United Offensive 1.51 uses {PROTOCOL})")

    def _command(self, text):
        # d = set configstring; x, y, z = the same, split over several commands
        kind, *args = text.split(" ", 2)
        if kind not in ("d", "x", "y", "z"):
            return
        value = args[1] if len(args) > 1 else ""
        if kind == "x":
            self._big = value
        elif kind in ("y", "z"):
            self._big += value
        if len(self._big) > MAX_BIG_STRING:
            raise DemoError("configstring is too long")
        if kind in ("d", "z"):
            try:
                index = int(args[0])
            except (IndexError, ValueError):
                raise DemoError("invalid configstring command") from None
            self._set_cs(index, value if kind == "d" else self._big)


def encode_gamestate(ack, decoder):
    """A gamestate message holding the decoder's current configstrings."""
    out = bytearray([SVC_GAMESTATE]) + struct.pack("<i", decoder.last_command)
    for index in sorted(decoder.cs):
        text = decoder.cs[index]
        if text:
            out.append(SVC_CONFIGSTRING)
            out += struct.pack("<h", index) + text.encode("latin1") + b"\0"
    return ack + deflate(bytes(out) + decoder.tail)


@dataclass
class MapSection:
    """One map load. Clips never extend outside a section."""
    number: int                 # 1-based
    map: str
    gametype: str
    mod: str
    recorder: int
    snapshots: int = 0
    first_time: int = 0         # server milliseconds
    last_time: int = 0
    restarts: int = 0           # a new round in S&D

    @property
    def seconds(self):
        return (self.last_time - self.first_time) / 1000


class Demo:
    def __init__(self, path):
        self.path = path
        try:
            with open(path, "rb") as f:
                self.data = f.read()
        except OSError as e:
            raise DemoError(f"cannot read demo: {e.strerror}") from e
        self.truncated = False

    def records(self):
        """(sequence, payload) pairs. Tolerates a recording that was cut short."""
        data, pos, self.truncated = self.data, 0, False
        while pos + 8 <= len(data):
            seq, length = struct.unpack_from("<ii", data, pos)
            if length == -1:
                return
            if not 0 <= length <= MAX_RECORD:
                raise DemoError(f"invalid record length at byte {pos}")
            if pos + 8 + length > len(data):
                break
            yield seq, data[pos + 8:pos + 8 + length]
            pos += 8 + length
        self.truncated = True

    def messages(self, decoder):
        count = 0
        for count, (seq, payload) in enumerate(self.records(), 1):
            try:
                message = decoder.feed(seq, payload)
            except DemoError as e:
                raise DemoError(f"message {count}: {e}") from e
            yield message
        if not count:
            raise DemoError("contains no messages; not a demo")

    def has_several_maps(self):
        """Quick check for a second gamestate, from each message's first byte."""
        found = 0
        for _, payload in self.records():
            found += inflate(payload[4:8])[:1] == bytes([SVC_GAMESTATE])
            if found > 1:
                return True
        return False

    def maps(self):
        """Every map load in the recording, without decoding snapshots."""
        decoder, sections = Decoder(snapshots=False), []
        for m in self.messages(decoder):
            if m.gamestate:
                server, system = (parse_info(decoder.cs.get(i, "")) for i in (0, 1))
                sections.append(MapSection(len(sections) + 1, server.get("mapname", ""),
                                           server.get("g_gametype", ""),
                                           system.get("fs_game", ""), decoder.client))
                continue
            section = sections[-1]
            section.restarts += sum(c.split(" ", 1)[0] == "n" for c in m.commands)
            if m.snap:
                if not section.snapshots:
                    section.first_time = m.snap.t
                section.snapshots += 1
                section.last_time = m.snap.t
        return sections
