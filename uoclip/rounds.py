"""Follows each S&D round: teams, deaths, result, killcam and chat."""
import re
from dataclasses import dataclass, field

from .demo import Decoder, parse_info
from .kills import KillTracker, player_name
from .tables import CLIENT_INDEX

AXIS, ALLIES = 1, 2
CS_SCORES = {AXIS: 5, ALLIES: 6}
JOIN_SECONDS = 5.0              # joining later than this means waiting for the next round
_TEAM = CLIENT_INDEX["team"]
# The announcement names the winner, except for draws, defusals and running out of time,
# where the score shows it a few seconds later.
_WINNERS = {"SD_ALLIESHAVEBEENELIMINATED": AXIS, "SD_AXISMISSIONACCOMPLISHED": AXIS,
            "SD_AXISHAVEBEENELIMINATED": ALLIES, "SD_ALLIEDMISSIONACCOMPLISHED": ALLIES}
_RESULTS = {*_WINNERS, "SD_ROUNDDRAW", "SD_EXPLOSIVESDEFUSED", "SD_TIMEHASEXPIRED"}


@dataclass
class Kill:
    t: float                    # seconds from the start of the map
    attacker: int
    attacker_name: str
    victim: int
    victim_name: str
    cause: str
    on_screen: bool             # seen through the attacker's eyes
    replay: bool                # shown again in the killcam
    enemy: bool                 # not a suicide, accident or team kill
    alive: dict = None          # team -> clients alive just before; live kills only
    team: int = 0               # attacker's team


@dataclass
class Round:
    map: int
    map_name: str
    gametype: str
    recorder: int
    number: int                 # restarts since the map loaded
    start: float
    end: float = 0.0
    result: str = None
    result_time: float = None
    winner: int = None
    kills: list = field(default_factory=list)
    chat: list = field(default_factory=list)        # (time, player, text)

    @property
    def live(self):
        return [k for k in self.kills if not k.replay]


def strip_colours(text):
    return re.sub(r"\^\^\d\d|\^\d", "", text)


def parse_chat(command):
    """(player, text) for a chat command, or None."""
    if command[:3] not in ('h "', 'i "'):
        return None
    # Player text always follows a colour code and \\x15, which players cannot type.
    match = re.match(r'[hi] "(.*?): (?:\^\d)?[\x14\x15](.*)"?$', command, re.S)
    if not match:
        return None
    player = re.sub(r"\(\x14GAME_\w+\x15\)|[\x14\x15]", "", strip_colours(match[1]))
    text = strip_colours(match[2]).rstrip('"').replace("\x14", "").replace("\x15", "").strip()
    return player, text


class _RoundTracker:
    def __init__(self):
        self.decoder = Decoder()
        self.kills = KillTracker(self.decoder)
        self.round = None

    def _begin(self, number, now):
        server = parse_info(self.decoder.cs.get(0, ""))
        self.round = Round(self.decoder.map_index + 1, server.get("mapname", ""),
                           server.get("g_gametype", ""), self.decoder.client, number, now)
        self.roster, self.dead = set(), set()
        self.scores = self._scores()

    def _scores(self):
        out = {}
        for team, index in CS_SCORES.items():
            text = self.decoder.cs.get(index, "")
            out[team] = int(text) if re.fullmatch(r"-?\d{1,6}", text, re.A) else 0
        return out

    def feed(self, m):
        """Yields each round when it is over."""
        found = list(self.kills.feed(m))
        if m.gamestate:
            if self.round:
                yield self.round
            self._begin(0, 0.0)
            return
        if not m.snap:
            return
        now = (m.snap.t - self.kills.start) / 1000
        for command in m.commands:
            if command == "n":
                yield self.round
                self._begin(self.round.number + 1, now)
                continue
            self._command(command, now)
        r = self.round
        r.end = now
        if r.result and r.winner is None and r.result != "SD_ROUNDDRAW":
            scores = self._scores()
            gained = [t for t in scores if scores[t] == self.scores[t] + 1]
            if len(gained) == 1:
                r.winner = gained[0]
        if now <= r.start + JOIN_SECONDS:
            self.roster.update(self._teams(m.snap))
        for k in found:
            self._kill(k, m.snap)

    @staticmethod
    def _teams(snap):
        return {n: c[_TEAM] for n, c in snap.cl.items() if c[_TEAM] in (AXIS, ALLIES)}

    def _command(self, command, now):
        r = self.round
        if command.startswith('c "SD_') and not r.result:
            name = re.match(r'c "(\w+)', command)[1]
            if name in _RESULTS:
                r.result, r.result_time, r.winner = name, now, _WINNERS.get(name)
        elif chat := parse_chat(command):
            if chat[0] != "console":
                r.chat.append((now, *chat))

    def _kill(self, k, snap):
        r = self.round
        teams = self._teams(snap)
        attacker, victim = k["attacker"], k["victim"]
        kill = Kill(k["t"], attacker, k["attacker_name"], victim, k["victim_name"], k["cause"],
                    k["on_pov"], k["replay"] and r.result is not None,
                    attacker in teams and victim in teams and teams[attacker] != teams[victim],
                    team=teams.get(attacker, 0))
        if not kill.replay:
            kill.alive = {team: frozenset(n for n in teams if teams[n] == team
                                          and n in self.roster and n not in self.dead)
                          for team in (AXIS, ALLIES)}
            self.dead.add(victim)
        r.kills.append(kill)


def rounds(demo):
    tracker = _RoundTracker()
    for m in demo.messages(tracker.decoder):
        yield from tracker.feed(m)
    if tracker.round:
        yield tracker.round
