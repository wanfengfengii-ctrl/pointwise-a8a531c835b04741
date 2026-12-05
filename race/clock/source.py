import time

from race.core import Problem, integer


class RaceClock:
    def __init__(self, tick=None):
        self._tick = tick if tick is not None else lambda: time.time_ns() // 1_000_000_000

    def opening_tick(self):
        return integer(self._tick(), 'clock_tick')

    def race_second(self, opening_tick):
        second = self.opening_tick() - opening_tick
        if second < 0:
            raise Problem(409, 'before_meeting_start')
        return second
