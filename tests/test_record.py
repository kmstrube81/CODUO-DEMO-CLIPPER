import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from uoclip.audio import FRAME, RATE, Timeline
from uoclip.capture import first_frame_time
from uoclip.errors import CaptureError, CutError, GameError, NotReadyError
from uoclip.install import check_map, check_mod, find_game


class InstallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.game = Path(temp.name)
        for folder in ("main", "uo", "mymod", "mods/other"):
            (self.game / folder).mkdir(parents=True)

    def test_accepts_installed_mods(self):
        for mod in ("", "mymod", "mods/other", "mods\\other"):
            check_mod(self.game, mod)

    def test_rejects_unsafe_mods(self):
        for mod in ("..", "../x", "mymod/..", "a b", "+quit", 'x"', "x;quit", "C:/x", "/x",
                    "mymod/", "mymod\n", "x" * 65):
            with self.assertRaisesRegex(GameError, "unsafe", msg=mod):
                check_mod(self.game, mod)

    def test_reports_missing_mod(self):
        with self.assertRaisesRegex(GameError, "not installed"):
            check_mod(self.game, "gone")

    def test_finds_maps_in_paks_and_folders(self):
        with zipfile.ZipFile(self.game / "uo" / "a.pk3", "w") as z:
            z.writestr("maps/MP/mp_packed.bsp", b"")
        (self.game / "uo" / "bad.pk3").write_bytes(b"not a zip")
        (self.game / "mymod" / "maps" / "mp").mkdir(parents=True)
        (self.game / "mymod" / "maps" / "mp" / "mp_loose.bsp").write_bytes(b"")
        check_map(self.game, "mymod", "mp_packed")
        check_map(self.game, "mymod", "mp_loose")
        with self.assertRaisesRegex(GameError, "not installed"):
            check_map(self.game, "", "mp_loose")
        with self.assertRaisesRegex(GameError, "unsafe"):
            check_map(self.game, "", "../mp_packed")

    def test_given_folder_must_hold_the_game(self):
        with self.assertRaises(GameError):
            find_game(self.game)


class TimelineTest(unittest.TestCase):
    def setUp(self):
        self.out = bytearray()
        self.line = Timeline(self.out.extend)
        self.packet = b"\x01\x00" * (RATE // 100 * 2)      # 10 ms

    def test_fills_gaps_but_not_jitter(self):
        self.line.add(self.packet, 5.0)
        self.line.add(self.packet, 5.013)
        self.assertEqual(len(self.out), 2 * len(self.packet))
        self.line.add(self.packet, 5.5)
        self.assertEqual(len(self.out), round(RATE * 0.51) * FRAME)
        self.assertEqual((self.line.start, self.line.peak), (5.0, 1))


class FirstFrameTest(unittest.TestCase):
    def test_uses_the_median(self):
        log = ("[x @ 1] 60 fps\n1700000000010000.000000\n[f @ 0a] 1700000000012000.000000\r\n"
               "1700000000900000.000000\nframe= 3\n")
        self.assertAlmostEqual(first_frame_time(log), 1700000000.012, places=4)
        with self.assertRaises(CaptureError):
            first_frame_time("nothing")


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class GameTest(unittest.TestCase):
    def setUp(self):
        from uoclip import game
        self.module = game
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.game = game.Game(Path("C:/Game"), "mymod", Path(temp.name), (1280, 720))
        self.game.folder.mkdir()
        self.log = self.game.folder / "console_mp.log"
        self.addCleanup(self.game.close)

    def write(self, text):
        with open(self.log, "ab") as f:
            f.write(text)
        self.game._read_log()

    def test_size_fits_the_desktop(self):
        fit = self.module.fit_size
        self.assertEqual(fit((1024, 768)), (1024, 768))
        self.assertEqual(fit((1280, 1024)), (1280, 960))
        self.assertEqual(fit((1920, 1080)), (1920, 1080))
        self.assertEqual(fit((2560, 1440)), (1920, 1080))
        self.assertEqual(fit((1024, 768), (1024, 576)), (1024, 576))
        width, height = fit((1366, 768))
        self.assertTrue(width <= 1366 and height <= 768 and not width % 2 and not height % 2)
        with self.assertRaises(GameError):
            fit((1024, 768), (1280, 720))

    def test_keep_awake_is_released(self):
        import ctypes
        from uoclip.awake import keep_awake

        def state():                    # what all programs together currently ask for
            flags = ctypes.c_ulong()
            ctypes.windll.powrprof.CallNtPowerInformation(16, None, 0, ctypes.byref(flags), 4)
            return flags.value
        before = state()
        with keep_awake():
            self.assertEqual(state() & 3, 3)
        self.assertEqual(state(), before)

    def test_command_uses_the_private_home(self):
        command = self.game.command()
        self.assertEqual(command[command.index("fs_homepath") + 1], str(self.game.home))
        self.assertEqual(command[-2:], ["+demo", "uoclip"])

    def test_follows_the_log(self):
        self.game._read_log()                           # not written yet
        self.write(b"cvar set cl_ingame 1\nCL_InitCGame:  3 seconds\n cvar set cl_in")
        self.assertIsNone(self.game.started)
        self.write(b"game 1\r\n")
        self.assertIsNotNone(self.game.started)
        self.assertIsNone(self.game.ended)
        self.write(b"----- CL_Shutdown -----\r\n")
        self.assertIsNotNone(self.game.ended)

    def test_reports_the_games_error(self):
        with self.assertRaisesRegex(GameError, "Illegible"):
            self.write(b"***\nERROR: Illegible server message 186\r\n")


if __name__ == "__main__":
    unittest.main()
