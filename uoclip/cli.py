import argparse
import sys

from .cutter import cut
from .demo import Demo
from .errors import CutError, DemoError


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
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except (DemoError, CutError) as e:
        print(f"Error: {_printable(str(e))}", file=sys.stderr)
        return 1
    return 0
