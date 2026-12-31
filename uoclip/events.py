"""Lists round starts, round ends and kills, and makes clips between any two of them."""
from dataclasses import dataclass

from .errors import CutError
from .rounds import ALLIES, AXIS

START, KILL, END = "start", "kill", "end"
MAX_SECONDS = 600
_WINNER = {AXIS: "Axis won", ALLIES: "Allies won"}


@dataclass
class Event:
    number: int                 # from 1, in demo order
    kind: str
    map: int
    map_name: str
    round: int
    t: float                    # seconds from the start of the map
    text: str
    on_screen: bool = False     # a kill seen through the killer's eyes
    kill: object = None


@dataclass
class Clip:
    """A range chosen by hand. Has what recording needs from a Moment."""
    number: str
    map: int
    start: float
    end: float
    text: str


def list_events(rounds):
    out = []

    def add(kind, r, t, text, on_screen=False, kill=None):
        out.append(Event(len(out) + 1, kind, r.map, r.map_name, r.number, t, text, on_screen,
                         kill))

    for r in rounds:
        name = f"Round {r.number}" if r.number else "Start of the recording"
        add(START, r, r.start, f"{name} starts" if r.number else f"{name} on this map")
        for k in r.kills:
            cause = k.cause.removeprefix("MOD_").removesuffix("_mp").replace("_", " ").lower()
            killer = k.attacker_name or "unknown"
            text = (f"{killer} killed {k.victim_name}" if k.attacker != k.victim
                    else f"{k.victim_name} died")
            add(KILL, r, k.t, f"{text} ({cause})" + (" - killcam" if k.replay else ""),
                k.on_screen, k)
        won = f" ({_WINNER[r.winner]})" if r.winner in _WINNER else ""
        add(END, r, r.end, f"Round {r.number} ends{won}")
    return out


def moment_events(events, moment):
    """The numbers of a moment's first and last kill."""
    first, last = (next(e.number for e in events if e.kill is k)
                   for k in (moment.kills[0], moment.kills[-1]))
    return first, last


def clip_between(first, last, map_seconds, clip):
    """A clip from one event to another. Kills get some room; round starts and ends are exact."""
    if first.map != last.map:
        raise CutError("the start and end are on different maps; a clip cannot cross a map load")
    start = first.t - clip["lead"] if first.kind == KILL else first.t
    end = last.t + clip["tail"] if last.kind == KILL else last.t
    start, end = max(start, 0.0), min(end, map_seconds)
    if end - start < 1:
        raise CutError("the end must come after the start")
    if end - start > MAX_SECONDS:
        raise CutError(f"clips can be at most {MAX_SECONDS // 60} minutes long")
    return Clip("manual", first.map, round(start, 3), round(end, 3),
                f"{first.text} to {last.text}")
