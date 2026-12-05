from dataclasses import dataclass

from race.clock.source import RaceClock
from race.core import Problem, text
from race.course.catalog import CourseCatalog
from race.course.gates import GatePoint


@dataclass(frozen=True)
class Meeting:
    meeting_id: str
    course_id: str
    opening_tick: int
    gates: tuple[GatePoint, ...]


def _meeting(record):
    row, points = record
    return Meeting(**row, gates=tuple(GatePoint(**point) for point in points))


def open_meeting(catalog: CourseCatalog, clock: RaceClock, meeting_id, course_id):
    meeting_id = text(meeting_id, 'meeting_id')
    course_id = text(course_id, 'course_id')
    existing = catalog.read_meeting(meeting_id)
    if existing is not None:
        meeting = _meeting(existing)
        if meeting.course_id != course_id:
            raise Problem(409, 'meeting_id_conflict')
        return meeting
    rows = catalog.read_route(course_id)
    if not rows:
        raise Problem(404, 'course_not_found')
    points = tuple(GatePoint(**row) for row in rows)
    opening = clock.opening_tick()
    catalog.insert_meeting(meeting_id, course_id, opening, points)
    return Meeting(meeting_id, course_id, opening, points)


def get_open_meeting(catalog: CourseCatalog, meeting_id):
    record = catalog.read_meeting(text(meeting_id, 'meeting_id'))
    if record is None:
        raise Problem(404, 'meeting_not_found')
    return _meeting(record)
