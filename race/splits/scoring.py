from race.clock.periods import build_pause_periods
from race.splits.segments import Segment


def score_segment(segment: Segment, actions):
    if segment.start is None or segment.end is None:
        raise ValueError('scoring requires both crossing receipts')
    start, end = segment.start.second, segment.end.second
    if end < start:
        raise ValueError('crossings must be in time order')
    paused_seconds = 0
    for pause in build_pause_periods(actions):
        pause_end = end if pause.end is None else pause.end
        paused_seconds += max(0, min(end, pause_end) - max(start, pause.start))
    return end - start - paused_seconds
