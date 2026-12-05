from dataclasses import dataclass


@dataclass(frozen=True)
class PausePeriod:
    start: int
    end: int | None


def build_pause_periods(actions):
    periods = []
    paused_at = None
    for action in actions:
        if action.kind == 'stop':
            if paused_at is not None:
                raise ValueError('a stop must follow a running clock')
            paused_at = action.second
        else:
            if action.kind != 'resume' or paused_at is None or action.second < paused_at:
                raise ValueError('a resume must end an existing pause')
            periods.append(PausePeriod(paused_at, action.second))
            paused_at = None
    if paused_at is not None:
        periods.append(PausePeriod(paused_at, None))
    return tuple(periods)
