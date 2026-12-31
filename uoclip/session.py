"""One open demo and everything known about it. Used by the window and the command line."""
from pathlib import Path

from .awake import keep_awake
from .batch import base_name, run_batch
from .demo import Demo
from .errors import CutError
from .events import clip_between, list_events
from .moments import find_moments
from .rounds import rounds


class Session:
    def __init__(self, path, settings):
        self.path, self.settings = Path(path), settings
        demo = Demo(path)
        self.sections = demo.maps()
        self.rounds = list(rounds(demo))
        self.truncated = demo.truncated
        self.report = find_moments(self.rounds, settings)
        self.moments = self.report.moments
        self.events = list_events(self.rounds)

    def moment(self, number):
        if not 1 <= number <= len(self.moments):
            raise CutError(f"choose moments from 1 to {len(self.moments)}")
        return self.moments[number - 1]

    def clip(self, first, last):
        """A clip between two event numbers."""
        for number in (first, last):
            if not 1 <= number <= len(self.events):
                raise CutError(f"choose events from 1 to {len(self.events)}")
        first, last = self.events[first - 1], self.events[last - 1]
        return clip_between(first, last, self.sections[first.map - 1].seconds,
                            self.settings["clip"])

    def preview(self, clips, *, game=None, say=print, progress=lambda done, total: None):
        """Shows clips full screen in the game, without recording."""
        from .playback import preview                       # needs Windows
        with keep_awake():
            return preview(self.path, self.sections, clips, game, say, progress)

    def record(self, clips, folder, presets, *, game=None, ffmpeg=None, size=None,
               overwrite=False, say=print, progress=lambda done, total: None):
        """Records and exports each clip. Returns a list of batch results."""
        from .record import TRIM, recorder                  # needs Windows
        maker = recorder(self.path, self.sections, game, ffmpeg, size)

        def kill_times(clip):
            return [k.t - clip.start - TRIM for r in self.rounds if r.map == clip.map
                    for k in r.kills]

        with keep_awake():
            return run_batch(
                clips, lambda c: base_name(self.path, c), Path(folder), presets,
                record=lambda c, path: maker.record(c.map, c.start, c.end, path, say),
                ffmpeg=maker.ffmpeg, settings=self.settings["export"], kill_times=kill_times,
                overwrite=overwrite, say=say, progress=progress)
