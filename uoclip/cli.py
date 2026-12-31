import argparse
import os
import sys
from pathlib import Path

from . import config
from .cutter import cut
from .demo import Demo
from .errors import CaptureError, ConfigError, CutError, DemoError, GameError
from .export import PRESETS
from .session import Session


def _clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}:{seconds:02}"


def _seconds(text):
    """Accepts 95, 95.5 or 1:35."""
    try:
        minutes, _, seconds = text.rpartition(":")
        return int(minutes or 0) * 60 + float(seconds)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a time like 95.5 or 1:35") from None


def _printable(text):
    return "".join(c if c.isprintable() else "?" for c in text)


def _info(args):
    demo = Demo(args.demo)
    for s in demo.maps():
        print(f"Map {s.number}: {_printable(s.map)}  gametype {_printable(s.gametype)}  "
              f"mod {_printable(s.mod) or '(none)'}  length {_clock(s.seconds)}  "
              f"restarts {s.restarts}")
    if demo.truncated:
        print("Note: the recording ends abruptly, but everything before that is usable.")


def _cut(args):
    result = cut(args.demo, args.output, args.start, args.end, args.map, args.force)
    print(f"Wrote {args.output}: map {result.map}, {result.seconds:.1f} seconds, "
          f"{result.snapshots} snapshots verified")


def _numbers(text):
    try:
        numbers = [int(n) for n in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a list like 1,3,4") from None
    return list(dict.fromkeys(numbers))


def _show(m, several_maps):
    view = "killcam" if m.killcam else "live"
    if not m.on_screen:
        view += ", OFF SCREEN"
    same = f"; same kill as #{m.same_as.number}" if m.same_as else ""
    where = f"map {m.map} " if several_maps else ""
    print(f"{m.number:4}  {m.score:5.0f}  {where}{_clock(m.start):>5}-{_clock(m.end):<5}  "
          f"r{m.round:<2}  {_printable(m.player):24.24}  "
          f"{', '.join(m.reasons) or 'kill'}  [{view}{same}]")


def _settings(args):
    return config.load(args.config
                       or (config.FILENAME if os.path.exists(config.FILENAME) else None))


def _size(text):
    try:
        width, height = (int(n) for n in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a size like 1280x720") from None
    if not (320 <= width <= 7680 and 240 <= height <= 4320) or width % 2 or height % 2:
        raise argparse.ArgumentTypeError("sizes must be even numbers, at least 320x240")
    return width, height


def _presets(text):
    names = list(dict.fromkeys(text.split(",")))
    if unknown := [n for n in names if n not in PRESETS]:
        raise argparse.ArgumentTypeError(f"unknown preset {unknown[0]!r}; choose from "
                                         f"{', '.join(PRESETS)}")
    return names


def _open(args):
    session = Session(args.demo, _settings(args))
    if session.truncated:
        print("Note: the recording ends abruptly, but everything before that is usable.")
    return session


def _clips(args):
    session = _open(args)
    if args.pick and (args.start or args.end) or not args.pick and not (args.start and args.end):
        raise CutError("give either --pick, or both --from and --to")
    if args.pick:
        clips = [session.moment(n) for n in args.pick]
        for m in clips:
            _show(m, True)
    else:
        clips = [session.clip(args.start, args.end)]
        c = clips[0]
        print(f"map {c.map} {_clock(c.start)}-{_clock(c.end)}  {_printable(c.text)}")
    return session, clips


def _say(text):
    print(_printable(text), flush=True)


def _preview(args):
    session, clips = _clips(args)
    print("Press Esc to stop." if len(clips) == 1 else "Press Space to skip a clip or Esc to stop.")
    session.preview(clips, game=args.game, say=_say)


def _record(args):
    session, clips = _clips(args)
    results = session.record(clips, args.out, args.preset, game=args.game, ffmpeg=args.ffmpeg,
                             size=args.size, overwrite=args.force, say=_say)
    print("\nFinished:")
    for r in results:
        for path in r.files:
            print(f"  #{r.number}  {path}  {path.stat().st_size / 1e6:.1f} MB")
        if r.error:
            print(f"  #{r.number}  FAILED: {_printable(r.error)}")
    return any(r.error for r in results)


def _events(args):
    shown = None
    for e in _open(args).events:
        if (e.map, e.round) != shown:
            print(f"Map {e.map} ({_printable(e.map_name)}), round {e.round}")
            shown = e.map, e.round
        print(f"{e.number:5}  {_clock(e.t):>5}  {'*' if e.on_screen else ' '} "
              f"{_printable(e.text)}")
    print("* = seen through the killer's eyes")


def _moments(args):
    session = _open(args)
    report, moments = session.report, session.moments
    if args.cut:
        folder = Path(args.out)
        chosen = [session.moment(n) for n in args.cut]
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise CutError(f"cannot create the output folder: {e.strerror}") from e
        for m in chosen:
            output = folder / f"{Path(args.demo).stem}_{m.number:03}.dm_3"
            cut(args.demo, output, m.start, m.end, m.map, args.force)
            print(f"Wrote {output}")
        return
    chosen = [m for m in moments if (args.all or m.on_screen)
              and (not args.recorder or m.recorder)
              and args.player.lower() in m.player.lower()]
    several_maps = len({m.map for m in moments}) > 1
    print("   #  score  time" + " " * (15 if several_maps else 9) + "round/player")
    for m in chosen[:args.top]:
        _show(m, several_maps)
    if not chosen:
        print("No moments match.")
    if len(chosen) > args.top:
        print(f"{len(chosen) - args.top} more; use --top to see them.")
    hidden = sum(not m.on_screen for m in moments)
    if hidden and not args.all:
        print(f"{hidden} moments happened off screen; use --all to include them.")
    if report.warmup_rounds:
        print(f"Skipped {report.warmup_rounds} warm-up round(s), which had kills but no result.")
    for number, gametype in report.unsupported:
        print(f"Skipped map {number}: gametype {_printable(gametype)!r} is not supported yet, "
              "only sd.")


def _config(args):
    try:
        with open(config.FILENAME, "x", encoding="utf-8") as f:
            f.write(config.default_text())
    except FileExistsError:
        raise ConfigError(f"{config.FILENAME} already exists here") from None
    except OSError as e:
        raise ConfigError(f"cannot write {config.FILENAME}: {e.strerror}") from e
    print(f"Wrote {config.FILENAME}. It is used whenever you run uoclip from this folder.")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="uoclip", description="CoD:UO 1.51 demo clipper")
    commands = parser.add_subparsers(required=True, metavar="command")
    p = commands.add_parser("info", help="list the maps in a demo")
    p.add_argument("demo")
    p.set_defaults(run=_info)
    p = commands.add_parser("cut", help="cut a clip out of a demo")
    p.add_argument("demo")
    p.add_argument("output")
    p.add_argument("start", type=_seconds, help="from the start of the map, e.g. 95.5 or 1:35")
    p.add_argument("end", type=_seconds)
    p.add_argument("--map", type=int, help="map number from 'info'; needed if there are several")
    p.add_argument("--force", action="store_true", help="replace an existing output file")
    p.set_defaults(run=_cut)
    p = commands.add_parser("moments", help="rank a demo's moments, and cut them by number")
    p.add_argument("demo")
    p.add_argument("--top", type=int, default=20, help="how many to list (default 20)")
    p.add_argument("--all", action="store_true", help="include moments nobody was watching")
    p.add_argument("--recorder", action="store_true", help="only the recording player's own")
    p.add_argument("--player", default="", help="only players whose name contains this")
    p.add_argument("--config", help=f"settings file (default: {config.FILENAME} if present)")
    p.add_argument("--cut", type=_numbers, metavar="N,N", help="cut these moments")
    p.add_argument("--out", default="clips", help="folder for --cut (default: clips)")
    p.add_argument("--force", action="store_true", help="replace existing clips")
    p.set_defaults(run=_moments)
    p = commands.add_parser("events", help="list round starts, round ends and kills")
    p.add_argument("demo")
    p.add_argument("--config", help=f"settings file (default: {config.FILENAME} if present)")
    p.set_defaults(run=_events)
    choose = argparse.ArgumentParser(add_help=False)
    choose.add_argument("demo")
    choose.add_argument("--pick", type=_numbers, metavar="N,N", help="numbers from 'moments'")
    choose.add_argument("--from", dest="start", type=int, metavar="N",
                        help="instead of --pick: start at this number from 'events'")
    choose.add_argument("--to", dest="end", type=int, metavar="N", help="and end at this one")
    choose.add_argument("--game", help="game folder, if it is not found automatically")
    choose.add_argument("--config",
                        help=f"settings file (default: {config.FILENAME} if present)")
    p = commands.add_parser("preview", parents=[choose],
                            help="watch moments full screen in the game, without recording")
    p.set_defaults(run=_preview)
    p = commands.add_parser("record", parents=[choose],
                            help="play moments in the game and save them as videos")
    p.add_argument("--preset", type=_presets, default=[], metavar="NAME,NAME",
                   help=f"also make versions for sharing: {', '.join(PRESETS)}")
    p.add_argument("--out", default="videos", help="output folder (default: videos)")
    p.add_argument("--size", type=_size, help="e.g. 1024x576 (default: largest that fits the "
                                              "desktop, 4:3 or 16:9 to match its shape)")
    p.add_argument("--ffmpeg", help="path to ffmpeg.exe, version 8.1 or later")
    p.add_argument("--force", action="store_true", help="record and export again, replacing videos")
    p.set_defaults(run=_record)
    p = commands.add_parser("config", help=f"write {config.FILENAME}, to change the scoring")
    p.set_defaults(run=_config)
    args = parser.parse_args(argv)
    try:
        return int(bool(args.run(args)))
    except (DemoError, CutError, ConfigError, GameError, CaptureError) as e:
        print(f"Error: {_printable(str(e))}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 1
