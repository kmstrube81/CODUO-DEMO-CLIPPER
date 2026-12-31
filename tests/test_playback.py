import sys
import unittest
from types import SimpleNamespace


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class PreviewTest(unittest.TestCase):
    def show(self, started=1.0, ended=None, running=True, key=None):
        from uoclip.playback import _show
        return _show(SimpleNamespace(started=started, ended=ended, running=running,
                                     pressed=lambda: key, poll=lambda: None), 5)

    def test_what_happens_next(self):
        from uoclip.game import ESCAPE, SPACE
        self.assertTrue(self.show(ended=6.0))
        self.assertTrue(self.show(key=SPACE))
        self.assertTrue(self.show(started=None, key=SPACE))
        self.assertFalse(self.show(key=ESCAPE))
        self.assertFalse(self.show(ended=6.0, key=ESCAPE))
        self.assertFalse(self.show(started=None, running=False))
        self.assertFalse(self.show(running=False))


if __name__ == "__main__":
    unittest.main()
