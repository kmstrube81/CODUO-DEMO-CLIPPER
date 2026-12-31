import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from uoclip import config
from uoclip.bitstream import Writer
from uoclip.cli import main
from uoclip.codec import Snapshot, write_snapshot
from uoclip.demo import TRAILER, Demo
from uoclip.errors import ConfigError
from uoclip.moments import find_moments, round_moments
from uoclip.rounds import ALLIES, AXIS, Kill, Round, parse_chat, rounds
from uoclip.tables import (CLIENT_INDEX, EMPTY_CLIENT, EMPTY_ENTITY, EMPTY_PLAYER, ENTITY_INDEX,
                           PLAYER_INDEX)

try:
    from tests.test_core import fields, gamestate, record
except ImportError:
    from test_core import fields, gamestate, record

CONFIG = config.load()
AXIS_WIN, ALLIES_WIN = "SD_ALLIESHAVEBEENELIMINATED", "SD_AXISHAVEBEENELIMINATED"


def make_round(events, result=None, result_time=None, winner=None, chat=(), size=3):
    """events: (time, attacker, victim[, cause, on_screen, replay]). Axis 1-9, allies 11-19."""
    r = Round(1, "mp_x", "sd", 1, 1, 0.0, 200.0, result, result_time, winner, chat=list(chat))
    alive = {AXIS: set(range(1, size + 1)), ALLIES: set(range(11, 11 + size))}
    for t, attacker, victim, *rest in events:
        cause, on_screen, replay = (*rest, *("bar_mp", True, False)[len(rest):])
        r.kills.append(Kill(t, attacker, f"p{attacker}", victim, f"p{victim}", cause, on_screen,
                            replay, (attacker < 10) != (victim < 10),
                            None if replay else {k: frozenset(v) for k, v in alive.items()},
                            AXIS if attacker < 10 else ALLIES))
        if not replay:
            alive[AXIS].discard(victim)
            alive[ALLIES].discard(victim)
    return r


def moments(*args, **kwargs):
    return round_moments(make_round(*args, **kwargs), CONFIG)


class Scoring(unittest.TestCase):
    def test_multikill_window(self):
        found = moments([(20, 1, 11), (28, 1, 12), (60, 1, 13)])
        self.assertEqual([len(m.kills) for m in found], [2, 1])
        self.assertIn("double kill", found[0].reasons)
        self.assertIn("3 kills this round", found[1].reasons)
        self.assertEqual((found[0].start, found[0].end), (15, 31))

    def test_clutch_kills_stay_together(self):
        found = moments([(10, 11, 2), (12, 11, 3), (30, 1, 11), (45, 1, 12), (60, 1, 13)],
                        AXIS_WIN, 60, AXIS)
        best = max(found, key=lambda m: m.score)
        self.assertEqual((best.client, len(best.kills)), (1, 3))
        self.assertEqual(best.reasons, ["triple kill", "1v3 clutch", "won the round"])

    def test_no_clutch_when_round_is_lost(self):
        found = moments([(10, 11, 2), (12, 11, 3), (30, 1, 11), (40, 12, 1)], ALLIES_WIN, 40, ALLIES)
        self.assertFalse(any("clutch" in reason for m in found for reason in m.reasons))

    def test_no_clutch_when_the_round_start_was_not_recorded(self):
        r = make_round([(10, 11, 2), (12, 11, 3), (30, 1, 11), (31, 1, 12), (32, 1, 13)],
                       AXIS_WIN, 32, AXIS)
        r.number = 0
        self.assertNotIn("1v3 clutch", max(round_moments(r, CONFIG), key=lambda m: m.score).reasons)

    def test_team_kills_and_suicides_do_not_count(self):
        self.assertEqual(moments([(10, 1, 2), (12, 3, 3)]), [])

    def test_only_visible_kills_shape_the_clip(self):
        found = moments([(20, 1, 11, "bar_mp", False), (26, 1, 12)])
        self.assertEqual((found[0].start, len(found[0].kills)), (21, 1))
        self.assertIn("1 more off screen", found[0].reasons)

    def test_killcam_links_to_live_kill(self):
        for live_visible, factor in ((True, 0.5), (False, 1)):
            live, cam = moments([(20, 1, 11, "bar_mp", live_visible), (32, 1, 11, "bar_mp", True, True)],
                                AXIS_WIN, 20, AXIS, size=1)
            self.assertIs(cam.same_as, live)
            self.assertIs(live.same_as, cam)
            self.assertTrue(cam.killcam and cam.on_screen)
            self.assertEqual(live.on_screen, live_visible)
            self.assertEqual(cam.score, 25 * factor)

    def test_unusual_kills_and_chat(self):
        found = moments([(20, 1, 11, "MOD_MELEE")], chat=[(21, "a", "NS!"), (22, "b", "hello")])
        self.assertEqual(found[0].score, 10 + 25 + 5 + 2 * 4)
        self.assertEqual(found[0].reasons, ["melee", "chat from 2"])


class Parsing(unittest.TestCase):
    def test_chat(self):
        self.assertEqual(parse_chat('h "\x15\x15^9(\x14GAME_DEAD\x15)^3Je^2rry^7: ^7\x15a: b"'),
                         ("Jerry", "a: b"))
        self.assertEqual(parse_chat('i "\x15\x15^9(\x14GAME_DEAD\x15)(\x14GAME_AXIS\x15)Bo^7: ^5\x15hi"'),
                         ("Bo", "hi"))
        self.assertIsNone(parse_chat('f "joined"'))


def match_demo(gametype="sd"):
    """A warm-up round, then one that Ann (axis) wins 1v1 on screen, with its killcam."""
    slot, data, seq = CLIENT_INDEX["name[0]"], gamestate(10, "mp_x", EMPTY_ENTITY, gametype), 10
    clients = {}
    for n, text, team in ((1, b"Ann\0", AXIS), (2, b"Bob\0", ALLIES)):
        clients[n] = list(EMPTY_CLIENT)
        clients[n][slot] = int.from_bytes(text, "little")
        clients[n][CLIENT_INDEX["team"]] = team
    commands = {60: ["n"], 200: [f'c "{AXIS_WIN}\x15" 2'], 220: ['h "\x15\x15Bob^7: ^7\x15ns"'],
                300: ["d 5 1"], 400: ["n"]}
    number = 0
    for frame in range(420):
        seq += 1
        w = Writer()
        for text in commands.get(frame, ()):
            number += 1
            w.byte(5)
            w.long(number)
            w.string(text)
        s = Snapshot()
        s.seq, s.t, s.flags, s.cl, s.ents = seq, 1000 + frame * 50, 0, clients, {}
        s.ps = dict(EMPTY_PLAYER, f=fields(EMPTY_PLAYER["f"], PLAYER_INDEX, clientNum=1))
        if any(at <= frame < at + 4 for at in (30, 200, 340)):
            s.ents[300] = fields(EMPTY_ENTITY, ENTITY_INDEX, eType=225, otherEntityNum=2,
                                 attackerEntityNum=1, eventParm=2)
        write_snapshot(w, s, {})
        w.byte(8)
        data += record(seq, w.out)
    return data + TRAILER


class WholeDemo(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "match.dm_3"
        self.path.write_bytes(match_demo())

    def test_rounds(self):
        found = list(rounds(Demo(self.path)))
        self.assertEqual([r.result for r in found], [None, AXIS_WIN, None])
        r = found[1]
        self.assertEqual((r.winner, r.result_time, r.chat), (AXIS, 10.0, [(11.0, "Bob", "ns")]))
        self.assertEqual([k.replay for k in r.kills], [False, True])
        self.assertEqual(r.kills[0].alive, {AXIS: {1}, ALLIES: {2}})

    def test_report(self):
        report = find_moments(list(rounds(Demo(self.path))), CONFIG)
        self.assertEqual([(m.number, m.killcam, m.on_screen) for m in report.moments],
                         [(1, False, True), (2, True, True)])
        self.assertEqual(report.warmup_rounds, 1)

    def test_other_gametypes_are_declined(self):
        self.path.write_bytes(match_demo("tdm"))
        report = find_moments(list(rounds(Demo(self.path))), CONFIG)
        self.assertEqual((report.moments, report.unsupported), ([], [(1, "tdm")]))

    def test_command_line_cut(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["moments", str(self.path), "--cut", "2,1", "--out",
                         str(self.folder / "clips")])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(self.folder / "clips")),
                         ["match_001.dm_3", "match_002.dm_3"])


class Settings(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "uoclip.toml")
            path.write_text(text, "utf-8")
            return config.load(path)

    def test_partial_file_keeps_defaults(self):
        changed = self.load("[score]\nmelee = 99")
        self.assertEqual(changed["score"]["melee"], 99)
        self.assertEqual(changed["clip"], CONFIG["clip"])

    def test_mistakes_are_reported(self):
        for text in ("[score]\nmele = 1", "[scores]\nmelee = 1", "[score]\nmelee = 'x'", "nonsense",
                     "[score]\nmelee = -1", "[find]\npraise = 3", "[score]\nmelee = nan"):
            with self.subTest(text), self.assertRaises(ConfigError):
                self.load(text)


if __name__ == "__main__":
    unittest.main()
