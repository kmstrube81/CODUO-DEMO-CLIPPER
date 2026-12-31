import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from uoclip.settings import Settings


class SettingsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patch = mock.patch.dict(os.environ, {"APPDATA": temp.name})
        patch.start()
        self.addCleanup(patch.stop)

    def test_remembers(self):
        s = Settings.load()
        s.discord_mb, s.presets = 50, ["instagram"]
        s.save()
        self.assertEqual(Settings.load(), s)

    def test_ignores_damage(self):
        Settings().save()
        for text in ("{", "[]", '{"discord_mb": "x", "presets": 3, "feed_top": -1, "game": null}'):
            Settings.file().write_text(text)
            self.assertEqual(Settings.load(), Settings())


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class AppTest(unittest.TestCase):
    def test_offered_sizes_fit(self):
        from uoclip.app import picture_sizes, size_label
        for desktop in ((1024, 768), (1366, 768), (1920, 1080), (2560, 1440), (768, 1024)):
            sizes = picture_sizes(desktop)
            self.assertEqual(len(sizes), len(set(sizes)))
            for width, height in sizes:
                self.assertTrue(width <= desktop[0] and height <= desktop[1])
                self.assertEqual((width % 2, height % 2), (0, 0))
            shapes = " ".join(map(size_label, sizes))
            self.assertTrue("(4:3)" in shapes and "(16:9)" in shapes)
        self.assertEqual(picture_sizes((1024, 768))[0], (1024, 768))
        self.assertEqual(picture_sizes((1920, 1080))[0], (1920, 1080))

    def test_finds_demos_newest_first(self):
        from uoclip.app import find_demos
        with tempfile.TemporaryDirectory() as folder:
            for i, name in enumerate(("uo/demos/a.dm_3", "mods/x/demos/b.dm_3", "uo/c.dm_3")):
                path = Path(folder, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                os.utime(path, (i, i))
            self.assertEqual([p.name for p in find_demos(Path(folder))], ["b.dm_3", "a.dm_3"])


if __name__ == "__main__":
    unittest.main()
