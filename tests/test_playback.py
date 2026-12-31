import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class PreviewTest(unittest.TestCase):
    def show(self, *polls, key=None, **state):
        """polls: what changes each time the game is looked at."""
        from uoclip.playback import _show
        player = SimpleNamespace(**{"clip": 1, "started": 1.0, "ended": None, "running": True}
                                 | state, pressed=lambda: key)
        polls, seen = iter(polls), []
        player.poll = lambda: vars(player).update(next(polls, {}))
        return *_show(player, [5, 5, 5], seen.append), seen

    def test_what_happens_after_one_clip(self):
        from uoclip.game import ESCAPE, SPACE
        self.assertEqual(self.show(ended=6.0), (1, True, [1]))
        self.assertEqual(self.show(key=SPACE), (1, True, [1]))
        self.assertEqual(self.show(started=None, key=SPACE), (1, True, [1]))
        self.assertEqual(self.show(key=ESCAPE), (1, False, [1]))
        self.assertEqual(self.show(ended=6.0, key=ESCAPE), (1, False, [1]))
        self.assertEqual(self.show(started=None, running=False), (1, False, [1]))
        self.assertEqual(self.show(running=False), (1, False, [1]))

    def test_follows_the_queue(self):
        self.assertEqual(self.show({}, {"clip": 2, "started": None}, {"started": 9.0},
                                   {"ended": 12.0}), (2, True, [1, 2]))

    def test_queued_clips_lead_to_each_other(self):
        from uoclip.game import Game
        with tempfile.TemporaryDirectory() as folder:
            game = Game(Path("x"), "mymod", Path(folder), (4, 3), True)
            game.clip_path.parent.mkdir(parents=True)
            game.clips = 3
            self.assertIn("exec uoclip2.cfg", game.command())
            for n in (2, 3):
                game.enqueue(n, lambda path: path.write_bytes(b""))
            text = [(game.folder / f"uoclip{n}.cfg").read_text() for n in (2, 3)]
        self.assertEqual(text, ['set nextdemo "exec uoclip3.cfg"\ndemo uoclip2\n',
                                'set nextdemo "quit"\ndemo uoclip3\n'])


if __name__ == "__main__":
    unittest.main()
