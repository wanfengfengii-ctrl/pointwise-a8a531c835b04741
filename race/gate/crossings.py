from race.clock.source import RaceClock
from race.core import Problem, integer, text
from race.course.meeting import get_open_meeting
from race.gate.entries import EntryRegister
from race.gate.progression import require_next_gate
from race.gate.receipts import CrossingReceipts


def cross(catalog, entries: EntryRegister, receipts: CrossingReceipts, clock: RaceClock,
          meeting_id, entry_id, request_id, gate_id):
    meeting = get_open_meeting(catalog, meeting_id)
    entry_id = integer(entry_id, 'entry_id', 1)
    request_id = text(request_id, 'request_id')
    gate_id = text(gate_id, 'gate_id')
    existing = receipts.find_by_request(meeting.meeting_id, request_id)
    if existing is not None:
        if (existing.entry_id, existing.gate_id) != (entry_id, gate_id):
            raise Problem(409, 'crossing_request_conflict')
        return existing
    entries.read_entry(meeting.meeting_id, entry_id)
    progress = receipts.read_progress(entry_id)
    gate = require_next_gate(meeting.gates, progress, gate_id)
    second = clock.race_second(meeting.opening_tick)
    if progress is not None and second < progress.second:
        raise Problem(409, 'crossing_second_regressed')
    return receipts.append(meeting.meeting_id, entry_id, request_id, gate, second)
