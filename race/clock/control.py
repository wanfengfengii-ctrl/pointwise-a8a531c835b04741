from race.clock.register import ClockAction, ClockRegister
from race.clock.source import RaceClock
from race.core import Problem, text


def clock_action(register: ClockRegister, clock: RaceClock, meeting_id, request_id, kind):
    meeting_id = text(meeting_id, 'meeting_id')
    request_id = text(request_id, 'request_id')
    if kind not in ('stop', 'resume'):
        raise Problem(400, 'invalid_clock_action')
    meeting = register.read_meeting_clock(meeting_id)
    existing = register.get_action_for_request(meeting_id, request_id)
    if existing is not None:
        if existing.kind != kind:
            raise Problem(409, 'clock_request_conflict')
        return existing
    previous = register.latest_action(meeting_id)
    second = clock.race_second(meeting.opening_tick)
    if second < meeting.sealed_before or (previous is not None and second < previous.second):
        raise Problem(409, 'clock_second_regressed')
    expected = 'resume' if previous is not None and previous.kind == 'stop' else 'stop'
    if kind != expected:
        raise Problem(409, 'invalid_clock_transition')
    action_id = 1 if previous is None else previous.action_id + 1
    return register.append_action(ClockAction(meeting_id, action_id, request_id, kind, second))
