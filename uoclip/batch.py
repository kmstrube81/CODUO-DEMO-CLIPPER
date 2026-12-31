"""Records and exports several moments, carrying on when one fails."""
from dataclasses import dataclass
from pathlib import Path

from .errors import CaptureError, CutError, DemoError, GameError, NotReadyError
from .export import PRESETS, probe
from .stop import check as check_stop

STARTED = 0.1                   # shown at once, so that a recording never looks stuck
_FAILURES = DemoError, CutError, GameError, CaptureError


@dataclass
class Result:
    number: int                 # the moment's number
    files: list                 # finished videos, new or already there
    error: str = ""


def base_name(source, moment):
    """Named by position rather than rank, which changes with the scoring."""
    def clock(t):
        return f"{int(t) // 60}m{int(t) % 60:02}"
    return f"{Path(source).stem}_map{moment.map}_{clock(moment.start)}-{clock(moment.end)}"


def run_batch(moments, name, folder, presets, *, record, ffmpeg, settings, kill_times,
              overwrite=False, say=print, progress=lambda done, total: None):
    """Records each moment unless its video exists, then makes the presets that are missing.

    record(moment, path) plays and saves one moment; kill_times(moment) gives the kills'
    times in its video.
    """
    results, steps = [], 1 + len(presets)

    def at(clip, step):
        progress(clip * steps + step, len(moments) * steps)

    for i, m in enumerate(moments, 1):
        check_stop()
        at(i - 1, 0)
        say(f"[{i}/{len(moments)}] {name(m)}")
        result = Result(m.number, [])
        results.append(result)
        try:
            path = folder / f"{name(m)}.mp4"
            if path.exists() and not overwrite:
                say("  already recorded")
            else:
                say("  making full quality original")
                at(i - 1, STARTED * steps)
                _record(record, m, path, say)
            result.files.append(path)
            master = probe(ffmpeg, path)
        except _FAILURES as e:
            result.error = str(e)
            say(f"  failed: {e}")
            continue
        for step, preset in enumerate(presets, 1):
            at(i - 1, step)
            output = folder / f"{name(m)}_{preset}.mp4"
            try:
                if output.exists() and not overwrite:
                    say(f"  {preset}: already made")
                else:
                    say(f"  making the {preset} version")
                    PRESETS[preset](ffmpeg, master, output, kill_times(m), settings)
                result.files.append(output)
            except _FAILURES as e:
                result.error = f"{preset}: {e}"
                say(f"  {preset} failed: {e}")
    at(len(moments), 0)
    return results


def _record(record, moment, path, say):
    try:
        record(moment, path)
    except NotReadyError:
        raise                           # trying again would not help
    except (GameError, CaptureError) as e:
        say(f"  failed, trying once more: {e}")
        record(moment, path)
