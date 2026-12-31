import unittest
from types import SimpleNamespace

from uoclip import stop
from uoclip.errors import CutError
from uoclip.events import clip_between, list_events, moment_events
from uoclip.rounds import ALLIES, Kill, Round

CLIP = {"lead": 5.0, "tail": 3.0}


def kill(t, replay=False):
    return Kill(t, 1, "Ann", 2, "Bob", "mosin_nagant_mp", True, replay, True)


class EventsTest(unittest.TestCase):
    def setUp(self):
        self.events = list_events([
            Round(1, "mp_a", "sd", 0, 0, 0.0, 30.0, kills=[kill(2)]),
            Round(1, "mp_a", "sd", 0, 1, 30.5, 90.0, winner=ALLIES,
                  kills=[kill(50), kill(80, True)]),
            Round(2, "mp_b", "dm", 0, 0, 0.0, 60.0)])

    def clip(self, a, b, length=90.0):
        c = clip_between(self.events[a - 1], self.events[b - 1], length, CLIP)
        return c.map, c.start, c.end

    def test_lists_everything_in_order(self):
        self.assertEqual([e.kind for e in self.events],
                         ["start", "kill", "end", "start", "kill", "kill", "end", "start", "end"])
        self.assertEqual([e.number for e in self.events], list(range(1, 10)))
        self.assertEqual(self.events[4].text, "Ann killed Bob (mosin nagant)")
        self.assertIn("killcam", self.events[5].text)
        self.assertIn("Allies won", self.events[6].text)

    def test_rounds_are_exact_and_kills_get_room(self):
        self.assertEqual(self.clip(4, 7), (1, 30.5, 90.0))
        self.assertEqual(self.clip(5, 5), (1, 45.0, 53.0))
        self.assertEqual(self.clip(4, 5), (1, 30.5, 53.0))
        self.assertEqual(self.clip(5, 7), (1, 45.0, 90.0))

    def test_stays_inside_the_map(self):
        self.assertEqual(self.clip(2, 2), (1, 0.0, 5.0))
        self.assertEqual(self.clip(6, 6, 81.0), (1, 75.0, 81.0))
        with self.assertRaisesRegex(CutError, "different maps"):
            self.clip(5, 9)

    def test_finds_a_moments_kills_even_at_the_same_time(self):
        kills = [kill(5), kill(5), kill(9)]
        events = list_events([Round(1, "mp_a", "sd", 0, 1, 0.0, 30.0, kills=kills)])
        self.assertEqual(moment_events(events, SimpleNamespace(kills=kills[1:])), (3, 4))
        self.assertEqual(moment_events(events, SimpleNamespace(kills=kills[:1])), (2, 2))

    def test_rejects_bad_ranges(self):
        with self.assertRaisesRegex(CutError, "after the start"):
            self.clip(7, 4)
        self.events[6].t = 700.0
        with self.assertRaisesRegex(CutError, "10 minutes"):
            self.clip(4, 7, 700.0)


class StopTest(unittest.TestCase):
    def test_stops_only_when_asked(self):
        stop.check()
        stop.requested.set()
        self.addCleanup(stop.requested.clear)
        with self.assertRaises(stop.Stopped):
            stop.check()


if __name__ == "__main__":
    unittest.main()
