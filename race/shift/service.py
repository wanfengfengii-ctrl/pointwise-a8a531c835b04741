from dataclasses import asdict

from race.clock.handoff import ClockCoverage, ClockNotice
from race.core import Problem, Response, text
from race.course.catalog import CourseCatalog
from race.shift.client import RefereeClient, RefereeUnavailable
from race.shift.records import ShiftRecords
from race.splits.clock_feed import ClockFeed

PENDING = Response(202, {'status': 'pending'})


def _as_notices(items):
    return tuple(asdict(ClockNotice(**item)) for item in items)


def _as_coverages(items):
    return tuple(asdict(ClockCoverage(**item)) for item in items)


def _owed(issued, received, key):
    received_keys = {key(item) for item in received}
    return tuple(item for item in issued if key(item) not in received_keys)


def _document(meeting_id, request_id, issued, received):
    try:
        notices = _as_notices(issued['notices'])
        coverages = _as_coverages(issued['coverages'])
        received_notices = _as_notices(received['notices'])
        received_coverages = _as_coverages(received['coverages'])
    except (TypeError, KeyError, Problem):
        # A referee answer that cannot be read as the documented originals proves no common cutoff.
        raise PENDING
    return {
        'status': 'signed',
        'meeting_id': meeting_id,
        'request_id': request_id,
        'issued': {'notices': notices, 'coverages': coverages},
        'received': {'notices': received_notices, 'coverages': received_coverages},
        'owed': {
            'notices': _owed(notices, received_notices, lambda item: item['action_id']),
            'coverages': _owed(coverages, received_coverages, lambda item: item['through']),
        },
    }


def issue_shift_record(catalog: CourseCatalog, feed: ClockFeed, records: ShiftRecords,
                       client: RefereeClient, meeting_id, request_id):
    meeting_id = text(meeting_id, 'meeting_id')
    request_id = text(request_id, 'request_id')
    if catalog.read_meeting(meeting_id) is None:
        raise Problem(404, 'meeting_not_found')
    existing = records.get_by_request(request_id)
    if existing is not None:
        if existing['meeting_id'] != meeting_id:
            raise Problem(409, 'shift_request_conflict')
        return existing
    try:
        registration = client.read_meeting(meeting_id)
    except RefereeUnavailable:
        raise PENDING
    if registration is None:
        # The timing meeting exists but the referee has not registered it: still pending.
        raise PENDING
    if not registration.get('shift_records', False):
        raise Problem(409, 'shift_records_disabled')
    try:
        first = client.snapshot(meeting_id)
        received = {
            'notices': [asdict(item) for item in feed.list_received_actions(meeting_id)],
            'coverages': [asdict(item) for item in feed.list_received_coverage(meeting_id)],
        }
        second = client.snapshot(meeting_id)
    except RefereeUnavailable:
        raise PENDING
    if first != second:
        # The referee originals changed while the timing list was read: no common cutoff proven.
        raise PENDING
    return records.save(_document(meeting_id, request_id, first, received))
