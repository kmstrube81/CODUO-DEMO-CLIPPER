"""Finds and ranks clip-worthy moments in S&D rounds."""
from dataclasses import dataclass, field

from .rounds import ALLIES, AXIS, rounds

GRENADES = {"MOD_GRENADE", "MOD_GRENADE_SPLASH"}
MULTIKILL_NAMES = {2: "double kill", 3: "triple kill", 4: "quad kill"}


@dataclass
class Moment:
    map: int
    map_name: str
    round: int
    start: float                # clip range, seconds from the start of the map
    end: float
    client: int
    player: str
    kills: list                 # those the clip is built around
    on_screen: bool             # seen through the player's eyes
    killcam: bool
    recorder: bool              # the player recorded the demo
    reasons: list
    score: float
    number: int = 0             # rank, from 1
    same_as: "Moment" = field(default=None, repr=False)     # live kill <-> its killcam


@dataclass
class Report:
    moments: list
    warmup_rounds: int = 0      # had kills but no result, so not part of the match
    unsupported: list = field(default_factory=list)     # (map, gametype)


def _clutch(live, result_winner, min_opponents):
    """(client, opponents, index of the first later kill) if a lone survivor won."""
    if result_winner not in (AXIS, ALLIES):
        return None
    for i, kill in enumerate(live):
        mine = kill.alive[result_winner] - {kill.victim}
        others = kill.alive[AXIS + ALLIES - result_winner] - {kill.victim}
        if len(mine) == 1 and kill.victim in kill.alive[result_winner]:
            return (min(mine), len(others), i + 1) if len(others) >= min_opponents else None
    return None


def _groups(kills, clutch_ids, find, clip):
    """Splits one player's kills into moments. Clutch kills stay together."""
    groups = []
    for kill in kills:
        last = groups[-1] if groups else None
        if last and (kill.t - last[-1].t <= find["multikill_gap"]
                     or id(kill) in clutch_ids and id(last[-1]) in clutch_ids) \
                and kill.t - last[0].t <= clip["max_length"]:
            last.append(kill)
        else:
            groups.append([kill])
    return groups


def _by_attacker(kills):
    out = {}
    for kill in kills:
        out.setdefault(kill.attacker, []).append(kill)
    return out


def _chat(chat, after, find, score):
    """(points, people talking) for the chat just after a moment."""
    talking, praising = set(), set()
    praise = {p.lower() for p in find["praise"]}
    for t, player, text in chat:
        if after <= t <= after + find["chat_window"]:
            talking.add(player)
            if text.lower().strip(" !.") in praise:
                praising.add(player)
    points = min(len(praising), 5) * score["praise"]
    if len(talking) >= find["chat_min_players"]:
        points += min(len(talking), 5) * score["chat_per_player"]
    return points, len(talking) if points else 0


def _count(n, name):
    return name if n == 1 else f"{n} {name}s"


def _make(r, group, config, winning, clutch, killcam, haul=0):
    find, score = config["find"], config["score"]
    shown = [k for k in group if k.on_screen]
    kills = shown or group
    points, reasons = score["kill"] * len(kills), []
    if len(kills) > 1:
        points += score[f"multikill_{min(len(kills), 5)}"]
        reasons.append(MULTIKILL_NAMES.get(len(kills), f"{len(kills)} kills"))
    if clutch and clutch[0] == kills[0].attacker and any(k.victim in clutch[2] for k in kills):
        points += score["clutch_per_opponent"] * clutch[1]
        reasons.append(f"1v{clutch[1]} clutch")
    for name, test in (("headshot", lambda k: k.cause == "MOD_HEAD_SHOT"),
                       ("melee", lambda k: k.cause.startswith("MOD_MELEE")),
                       ("grenade", lambda k: k.cause in GRENADES or "grenade" in k.cause),
                       ("pistol", lambda k: k.cause in find["pistols"])):
        n = sum(map(test, kills))
        if n:
            points += score[name] * n
            reasons.append(_count(n, name + " kill" if name == "pistol" else name))
    if haul > 2 and haul > len(kills):
        points += score["round_haul"] * (haul - 2)
        reasons.append(f"{haul} kills this round")
    if any((k.attacker, k.victim) == winning for k in kills):
        points += score["round_win"]
        reasons.append("won the round")
    if not killcam:
        extra, people = _chat(r.chat, kills[-1].t, find, score)
        points += extra
        if people:
            reasons.append(f"chat from {people}")
    if len(kills) < len(group):
        reasons.append(f"{len(group) - len(kills)} more off screen")
    start = max(r.start, kills[0].t - config["clip"]["lead"])
    if killcam:
        start = max(start, r.result_time)
    return Moment(r.map, r.map_name, r.number, round(start, 3),
                  round(min(r.end, kills[-1].t + config["clip"]["tail"]), 3),
                  kills[0].attacker, kills[0].attacker_name or "unknown", kills, bool(shown),
                  killcam, kills[0].attacker == r.recorder, reasons, points)


def round_moments(r, config):
    find, clip = config["find"], config["clip"]
    live = r.live
    winning = None
    if r.result in ("SD_ALLIESHAVEBEENELIMINATED", "SD_AXISHAVEBEENELIMINATED"):
        before = [k for k in live if k.t <= r.result_time]
        if before and before[-1].enemy and before[-1].team == r.winner:
            winning = before[-1].attacker, before[-1].victim
    clutch, clutch_ids = None, set()
    deciding = [k for k in live if r.result_time is None or k.t <= r.result_time]
    # Round 0 may have begun before the recording, so who was alive is unknown.
    found = r.number and _clutch(deciding, r.winner, find["clutch_min_opponents"])
    if found:
        client, opponents, first = found
        kills = [k for k in deciding[first:] if k.attacker == client and k.enemy]
        clutch = client, opponents, {k.victim for k in kills}
        clutch_ids = {id(k) for k in kills}
    out, by_kill = [], {}
    for kills in _by_attacker(k for k in live if k.enemy).values():
        haul = sum(k.on_screen for k in kills)
        for group in _groups(kills, clutch_ids, find, clip):
            moment = _make(r, group, config, winning, clutch, False, haul)
            out.append(moment)
            for k in group:
                by_kill[k.attacker, k.victim] = moment, k
    for kills in _by_attacker(k for k in r.kills if k.replay and k.enemy).values():
        moment = _make(r, kills, config, winning, clutch, True)
        last = moment.kills[-1]
        original = by_kill.get((last.attacker, last.victim))
        if original:
            moment.same_as, original[0].same_as = original[0], original[0].same_as or moment
            if moment.on_screen and original[1].on_screen:
                moment.score *= config["score"]["repeat_killcam"]
        out.append(moment)
    return out


def find_moments(demo, config):
    report, everything = Report([]), list(rounds(demo))
    last_round = {r.map: r.number for r in everything}
    for r in everything:
        if r.gametype != "sd":
            if (r.map, r.gametype) not in report.unsupported:
                report.unsupported.append((r.map, r.gametype))
        elif r.result or r.number == last_round[r.map]:
            report.moments += round_moments(r, config)
        elif r.kills:
            report.warmup_rounds += 1
    report.moments.sort(key=lambda m: (not m.on_screen, -m.score, m.map, m.start))
    for number, moment in enumerate(report.moments, 1):
        moment.number = number
    return report
