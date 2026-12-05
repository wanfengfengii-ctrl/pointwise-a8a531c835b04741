from dataclasses import dataclass

from race.clock.register import ClockRegister
from race.clock.source import RaceClock
from race.core import Problem, integer, text


@dataclass(frozen=True)
class ClockNotice:
    meeting_id: str
    action_id: int
    kind: str
    second: int

    def __post_init__(self):
        text(self.meeting_id, 'meeting_id')
        integer(self.action_id, 'action_id', 1)
        integer(self.second, 'second')
        expected = 'stop' if self.action_id % 2 else 'resume'
        if self.kind != expected:
            raise Problem(400, 'invalid_notice_kind')


@dataclass(frozen=True)
class ClockCoverage:
    meeting_id: str
    through: int
    prefix_count: int

    def __post_init__(self):
        text(self.meeting_id, 'meeting_id')
        integer(self.through, 'through')
        integer(self.prefix_count, 'prefix_count')
        if self.through == 0 and self.prefix_count:
            raise Problem(400, 'invalid_empty_coverage')


def read_clock_notices(register: ClockRegister, meeting_id):
    meeting_id = text(meeting_id, 'meeting_id')
    register.read_meeting_clock(meeting_id)
    return tuple(
        ClockNotice(action.meeting_id, action.action_id, action.kind, action.second)
        for action in register.read_actions(meeting_id)
    )


def seal_clock_coverage(register: ClockRegister, clock: RaceClock, meeting_id, through):
    meeting_id = text(meeting_id, 'meeting_id')
    through = integer(through, 'through')
    meeting = register.read_meeting_clock(meeting_id)
    if through > meeting.sealed_before and through > clock.race_second(meeting.opening_tick):
        raise Problem(409, 'coverage_in_future')
    coverage = ClockCoverage(meeting_id, through, register.seal_before(meeting_id, through))
    if meeting.shift_records:
        register.archive_coverage(meeting_id, through, coverage.prefix_count)
    return coverage


def read_clock_coverage_originals(register: ClockRegister, meeting_id):
    meeting_id = text(meeting_id, 'meeting_id')
    register.read_meeting_clock(meeting_id)
    return tuple(
        ClockCoverage(item['meeting_id'], item['through'], item['prefix_count'])
        for item in register.read_coverage_originals(meeting_id)
    )
