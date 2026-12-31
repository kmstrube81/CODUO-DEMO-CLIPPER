"""Fast tests on a small invented demo, so they need no real recording."""
import contextlib
import io
import random
import struct
import tempfile
import unittest
from pathlib import Path

from uoclip.bitstream import Reader, Writer, deflate, inflate
from uoclip.cli import main
from uoclip.codec import Snapshot, write_entity, write_snapshot
from uoclip.cutter import build_clip, cut
from uoclip.demo import MAX_RECORD, TRAILER, Decoder, Demo
from uoclip.errors import CutError, DemoError
from uoclip.kills import kills
from uoclip.tables import (CLIENT_INDEX, EMPTY_CLIENT, EMPTY_ENTITY, EMPTY_PLAYER, ENTITY_INDEX,
                           PLAYER_INDEX)

ACK = b"\1\0\0\0"
FRAMES = 200                    # per map, 50 ms apart


def record(seq, raw):
    payload = ACK + deflate(raw)
    return struct.pack("<ii", seq, len(payload)) + payload


def fields(empty, index, **values):
    new = list(empty)
    for name, value in values.items():
        new[index[name]] = value
    return new


def gamestate(seq, name, baseline, gametype="sd"):
    w = Writer(b"\2")
    w.long(0)
    for i, text in ((0, f"\\mapname\\{name}\\g_gametype\\{gametype}\\protocol\\22"),
                    (1, "\\fs_game\\testmod"), (7, "kar98k_mp bar_mp")):
        w.byte(3)
        w.short(i)
        w.string(text)
    w.byte(4)
    w.bits(70, 10)
    write_entity(w, EMPTY_ENTITY, baseline)
    w.byte(8)
    w.long(1)                   # recorder
    w.long(0)
    w.byte(8)
    return record(seq, w.out)


def make_demo(maps=("mp_one", "mp_two")):
    """Deltas reach three frames back; a kill at frame 100 is replayed at 120."""
    rng, out, seq = random.Random(1), b"", 10
    player = CLIENT_INDEX["name[0]"]
    for name in maps:
        baseline = fields(EMPTY_ENTITY, ENTITY_INDEX, eType=3, weapon=2)
        out += gamestate(seq, name, baseline)
        clients = {}
        for n, text in ((1, b"Ann\0"), (2, b"Bob\0")):
            clients[n] = list(EMPTY_CLIENT)
            clients[n][player] = struct.unpack("<i", text)[0]
        history, command = [], 0
        for frame in range(FRAMES):
            seq += 1
            s = Snapshot()
            s.seq, s.t, s.flags = seq, 5000 + frame * 50, 0
            s.ps = dict(EMPTY_PLAYER, f=fields(
                EMPTY_PLAYER["f"], PLAYER_INDEX, commandTime=s.t, clientNum=1,
                **{"origin[0]": rng.randrange(-9000, 9000) / 8, "viewangles[1]": 90.0}))
            s.ents = {70: fields(baseline, ENTITY_INDEX, **{"pos.trBase[0]": frame * 1.5})}
            if frame % 40 < 20:
                s.ents[71] = fields(EMPTY_ENTITY, ENTITY_INDEX, eType=12, eFlags=frame)
            if 100 <= frame < 105 or 120 <= frame < 125:
                s.ents[300] = fields(EMPTY_ENTITY, ENTITY_INDEX, eType=225, otherEntityNum=2,
                                     attackerEntityNum=1, eventParm=2)
            s.cl = clients
            w = Writer()
            if frame % 10 == 5:
                command += 1
                w.byte(5)
                w.long(command)
                w.string(f"d 20 value{frame}")
            base = history[-3] if len(history) >= 3 and frame % 50 else None
            write_snapshot(w, s, {70: baseline}, base)
            w.byte(8)
            out += record(seq, w.out)
            history.append(s)
        for _ in range(2):      # the server sends empty messages before a map change
            seq += 1
            out += record(seq, b"\x08")
        seq += 5
    return out + TRAILER


DEMO = make_demo()


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.write("in.dm_3", DEMO)

    def write(self, name, data):
        path = self.folder / name
        path.write_bytes(data)
        return path

    def leftovers(self):
        return sorted(p.name for p in self.folder.iterdir())


class Bits(unittest.TestCase):
    def test_huffman(self):
        data = random.Random(2).randbytes(5000) + bytes(range(256))
        self.assertEqual(inflate(deflate(data))[:len(data)], data)

    def test_mixed_bits_and_bytes(self):
        rng, w, expected = random.Random(3), Writer(), []
        for _ in range(3000):
            kind = rng.choice(["bits", "byte", "short", "long", "packed", "float", "flag"])
            args = ()
            if kind in ("bits", "packed"):
                args = (rng.randint(1, 32),)
                value = rng.getrandbits(args[0])
            elif kind == "float":
                value = rng.choice([0.0, -4096.0, 4096.0, 1.5, float(rng.randrange(-4000, 4000))])
            else:
                value = {"byte": rng.randrange(256), "short": rng.randrange(-32768, 32768),
                         "long": rng.randrange(-2**31, 2**31), "flag": rng.randrange(2)}[kind]
            getattr(w, kind)(value, *args)
            expected.append((kind, args, value))
        r = Reader(bytes(w.out))
        for kind, args, value in expected:
            self.assertEqual(getattr(r, kind)(*args), value)

    def test_reading_past_the_end(self):
        for read in (Reader.flag, Reader.byte, Reader.short, Reader.long, Reader.string,
                     lambda r: r.bits(9), lambda r: r.packed(32)):
            with self.assertRaises(DemoError):
                read(Reader(b""))


class Decoding(Base):
    def test_maps(self):
        maps = Demo(self.path).maps()
        self.assertEqual([(m.number, m.map, m.mod, m.snapshots) for m in maps],
                         [(1, "mp_one", "testmod", FRAMES), (2, "mp_two", "testmod", FRAMES)])
        self.assertAlmostEqual(maps[1].seconds, 9.95)

    def test_kills(self):
        found = [(k["map"], k["t"], k["attacker_name"], k["victim_name"], k["cause"], k["replay"])
                 for k in kills(Demo(self.path))]
        self.assertEqual(found, [(n, t, "Ann", "Bob", "bar_mp", replay) for n in (1, 2)
                                 for t, replay in ((5.0, False), (6.0, True))])

    def test_split_configstring(self):
        d = Decoder()
        for command in ("x 9 abc", "y 9 def", "z 9 ghi"):
            d._command(command)
        self.assertEqual(d.cs, {9: "abcdefghi"})

    def test_abrupt_end_is_usable(self):
        demo = Demo(self.write("short.dm_3", DEMO[:-300]))
        self.assertEqual(len(demo.maps()), 2)
        self.assertTrue(demo.truncated)

    def test_bad_files(self):
        first = struct.unpack_from("<i", DEMO, 4)[0] + 8
        cases = {"empty": b"", "text": b"this is not a demo at all", "no gamestate": DEMO[first:],
                 "huge record": struct.pack("<ii", 1, MAX_RECORD + 1),
                 "negative": struct.pack("<ii", 1, -5),
                 "protocol": record(1, b"\2\0\0\0\0\3\0\0\\protocol\\1\0\x08" + bytes(8) + b"\x08")}
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(DemoError):
                Demo(self.write("bad.dm_3", data)).maps()
        with self.assertRaises(DemoError):
            Demo(self.folder / "missing.dm_3")


class Cutting(Base):
    def states(self, path, map_number=1):
        d = Decoder()
        return [(m.seq, m.snap.state(), dict(d.cs)) for m in Demo(path).messages(d)
                if m.snap and d.map_index == map_number - 1]

    def test_clip_matches_source(self):
        out = self.folder / "clip.dm_3"
        for number, start, end in ((1, 0, 3), (2, 2.52, 4), (1, 9, 9.95)):
            with self.subTest(number=number, start=start):
                result = cut(self.path, out, start, end, number, overwrite=True)
                source = [s for s in self.states(self.path, number)
                          if start * 1000 <= s[1][0] - 5000 <= end * 1000]
                self.assertEqual(self.states(out), source)
                self.assertEqual(result.snapshots, len(source))
        self.assertEqual(self.path.read_bytes(), DEMO)

    def test_never_crosses_a_map_load(self):
        out = self.folder / "clip.dm_3"
        cut(self.path, out, 9, 500, map_number=1)
        self.assertEqual([m.map for m in Demo(out).maps()], ["mp_one"])
        self.assertIsNotNone(list(Demo(out).messages(Decoder()))[-1].snap)

    def test_must_choose_between_maps(self):
        with self.assertRaisesRegex(CutError, "1 = mp_one, 2 = mp_two"):
            build_clip(Demo(self.path), 0, 1)
        build_clip(Demo(self.write("one.dm_3", make_demo(["mp_one"]))), 0, 1)

    def test_bad_requests(self):
        for args in ((3, 2), (-1, 2), (0, float("nan")), (500, 600, 1), (0, 1, 3), (0, 1, 0)):
            with self.subTest(args), self.assertRaises(CutError):
                build_clip(Demo(self.path), *args)

    def test_never_overwrites_source_or_existing_file(self):
        with self.assertRaisesRegex(CutError, "source"):
            cut(self.path, self.folder / "IN.dm_3" if (self.folder / "IN.dm_3").exists()
                else self.path, 0, 1, 1, overwrite=True)
        other = self.write("other.dm_3", b"keep")
        with self.assertRaisesRegex(CutError, "exists"):
            cut(self.path, other, 0, 1, 1)
        self.assertEqual(other.read_bytes(), b"keep")
        self.assertEqual(self.path.read_bytes(), DEMO)
        self.assertEqual(self.leftovers(), ["in.dm_3", "other.dm_3"])

    def test_missing_delta_base_keeps_commands(self):
        records, pos = [], 0
        while pos < len(DEMO) - 8:
            size = 8 + struct.unpack_from("<i", DEMO, pos + 4)[0]
            records.append(DEMO[pos:pos + size])
            pos += size
        del records[1 + 32]                     # frame 32; frame 35 needs it and has a command
        path = self.write("lost.dm_3", b"".join(records) + TRAILER)
        out = self.folder / "clip.dm_3"
        cut(path, out, 1, 3, 1)
        self.assertIn("value35", [cs.get(20) for _, _, cs in self.states(out)])

    def with_downloads(self, op):
        """The demo with a download in front of what each tenth message holds."""
        out, pos = b"", 0
        while pos < len(DEMO) - 8:
            seq, size = struct.unpack_from("<ii", DEMO, pos)
            raw = inflate(DEMO[pos + 12:pos + 8 + size])
            out += record(seq, op + raw if seq % 10 == 5 and raw[0] != 2 else raw)
            pos += 8 + size
        return self.write("downloads.dm_3", out + TRAILER)

    def test_downloads_are_read_but_never_copied(self):
        redirect = (b"\6" + struct.pack("<h", -1) + b"http://x.test/a.pk3\0"
                    + struct.pack("<ii", 9, 1))
        path, clean = self.with_downloads(redirect * 2), self.write("clean.dm_3", DEMO)
        self.assertEqual([s.snapshots for s in Demo(path).maps()], [FRAMES, FRAMES])
        for start, end in ((1, 6), (3.27, 10)):
            data, _ = build_clip(Demo(path), start, end, 1)
            self.assertEqual(data, build_clip(Demo(clean), start, end, 1)[0])
        for _, payload in Demo(self.write("clip.dm_3", data)).records():
            self.assertNotIn(b"http", inflate(payload[4:]))

    def test_other_downloads_are_refused(self):
        path = self.with_downloads(b"\6" + struct.pack("<hih", 0, 5, 2) + b"ab")
        with self.assertRaisesRegex(DemoError, "file download"):
            Demo(path).maps()

    def test_random_damage_fails_cleanly(self):
        rng, rejected = random.Random(4), 0
        source = make_demo(["mp_one"])
        for i in range(150):
            data = bytearray(source)
            for _ in range(rng.choice([1, 5, 50])):
                data[rng.randrange(len(data))] = rng.randrange(256)
            if i % 5 == 0:
                del data[rng.randrange(len(data)):]
            path = self.write("bad.dm_3", bytes(data))
            try:
                list(kills(Demo(path)))
                build_clip(Demo(path), 1, 6, 1)
            except (DemoError, CutError):
                rejected += 1
        self.assertGreater(rejected, 20)


class CommandLine(Base):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_info_and_cut(self):
        code, out, _ = self.run_cli("info", self.path)
        self.assertEqual((code, out.count("\n")), (0, 2))
        code, out, _ = self.run_cli("cut", self.path, self.folder / "c.dm_3", "0:01", "3.5",
                                    "--map", 2)
        self.assertEqual(code, 0)
        self.assertIn("51 snapshots verified", out)
        code, _, err = self.run_cli("cut", self.path, self.folder / "d.dm_3", 0, 1)
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Error: this demo has 2 maps"))


if __name__ == "__main__":
    unittest.main()
