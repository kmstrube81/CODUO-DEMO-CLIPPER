import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from uoclip import batch, export
from uoclip.errors import CaptureError, GameError, NotReadyError


class ExportTest(unittest.TestCase):
    def video(self, seconds, width=1440, height=1080):
        return export.Video(Path("x.mp4"), seconds, width, height)

    def test_bitrate_keeps_under_the_limit(self):
        for seconds in (10, 45, 120):
            rate, _ = export.fit_bitrate(self.video(seconds), 20_000_000)
            self.assertLess((rate + export.AUDIO_RATE) * seconds / 8, 20_000_000)

    def test_long_clips_get_a_smaller_picture(self):
        self.assertEqual(export.fit_bitrate(self.video(10), 20_000_000)[1], 1080)
        _, height = export.fit_bitrate(self.video(45), 20_000_000)
        self.assertTrue(480 < height < 1080 and height % 2 == 0)
        with self.assertRaises(CaptureError):
            export.fit_bitrate(self.video(3600), 20_000_000)

    def test_boost(self):
        log = "  Integrated loudness:\n    I:         -30.5 LUFS\n    Peak:      -20.0 dBFS\n"
        self.assertAlmostEqual(export.boost(log), 14.5)
        self.assertAlmostEqual(export.boost(log.replace("-20.0", "-10.0")), 13)  # loud peaks
        self.assertEqual(export.boost(log.replace("-30.5", "-70.0")), 0)         # silence
        self.assertEqual(export.boost(log.replace("-20.0", "-inf")), 0)
        self.assertEqual(export.boost(""), 0)

    def test_feed_periods(self):
        hold = export.FEED_SECONDS
        self.assertEqual(export.feed_periods([1, 2], 60),
                         [(1, 2, 1), (2, 1 + hold, 2), (1 + hold, 2 + hold, 1)])
        self.assertEqual(export.feed_periods([-1, 59, 70, -20], 60),
                         [(0, hold - 1, 1), (59, 60, 1)])
        self.assertEqual(max(n for *_, n in export.feed_periods(range(6), 60)),
                         export.FEED_LINES)
        self.assertEqual(export.feed_periods([], 60), [])

    def test_failed_exports_leave_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "new" / "a.mp4"
            with self.assertRaises(CaptureError), export.finished_file(path) as part:
                part.write_bytes(b"half")
                raise CaptureError("stopped")
            self.assertEqual(list(path.parent.iterdir()), [])


class BatchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder, self.calls, self.failures = Path(temp.name), [], {}

    def record(self, m, path):
        self.calls.append(m.number)
        if self.failures.get(m.number):
            raise self.failures[m.number].pop(0)
        path.write_bytes(b"video")

    def preset(self, ffmpeg, master, output, kills, settings):
        output.write_bytes(b"small")

    def run_batch(self, presets=("discord",), **options):
        moments = [SimpleNamespace(number=n) for n in (1, 2, 3)]
        with (mock.patch.object(batch, "probe"),
              mock.patch.dict(batch.PRESETS, {"discord": self.preset})):
            return batch.run_batch(moments, lambda m: f"clip{m.number}", self.folder, presets,
                                   record=self.record, ffmpeg="", settings={},
                                   kill_times=lambda m: [], say=lambda text: None, **options)

    def test_carries_on_after_failures(self):
        self.failures = {1: [GameError("once")], 2: [GameError("a"), CaptureError("b")]}
        results = self.run_batch()
        self.assertEqual([r.error for r in results], ["", "b", ""])
        self.assertEqual([len(r.files) for r in results], [2, 0, 2])
        self.assertEqual(self.calls, [1, 1, 2, 2, 3])

    def test_does_not_retry_what_cannot_work(self):
        self.failures = {1: [NotReadyError("no map")]}
        self.assertEqual(self.run_batch()[0].error, "no map")
        self.assertEqual(self.calls, [1, 2, 3])

    def test_only_makes_what_is_missing(self):
        self.run_batch()
        (self.folder / "clip2.mp4").unlink()
        self.calls.clear()
        self.run_batch()
        self.assertEqual(self.calls, [2])
        self.run_batch(overwrite=True)
        self.assertEqual(self.calls, [2, 1, 2, 3])

    def test_progress_moves_at_once_and_never_back(self):
        for presets in ((), ("discord",)):
            seen = []
            self.run_batch(presets, overwrite=True,
                           progress=lambda done, total: seen.append(done / total * 3))
            self.assertAlmostEqual(seen[1], 0.1)
            self.assertEqual((seen, seen[-1]), (sorted(seen), 3))

    def test_a_failed_preset_keeps_the_recording(self):
        with mock.patch.object(self, "preset", side_effect=CaptureError("too long")):
            result = self.run_batch()[0]
        self.assertEqual((len(result.files), result.error), (1, "discord: too long"))

    def test_names_do_not_depend_on_rank(self):
        m = SimpleNamespace(number=4, map=2, start=610.24, end=645.5)
        self.assertEqual(batch.base_name("demos/game.dm_3", m), "game_map2_10m10-10m45")


if __name__ == "__main__":
    unittest.main()
