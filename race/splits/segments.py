from dataclasses import dataclass

from race.core import Problem, text
from race.course.gates import adjacent_gate_pairs
from race.course.meeting import get_open_meeting
from race.gate.entries import EntryRegister
from race.gate.receipts import CrossingReceipt, CrossingReceipts


@dataclass(frozen=True)
class Segment:
    meeting_id: str
    entry_id: int
    from_gate: str
    to_gate: str
    start: CrossingReceipt | None
    end: CrossingReceipt | None

    @property
    def crossing_ids(self):
        return tuple(receipt.crossing_id for receipt in (self.start, self.end) if receipt is not None)


def resolve_segment(catalog, entries: EntryRegister, receipts: CrossingReceipts,
                    meeting_id, entry_id, from_gate, to_gate):
    meeting = get_open_meeting(catalog, meeting_id)
    entry = entries.read_entry(meeting.meeting_id, entry_id)
    pair = text(from_gate, 'from_gate'), text(to_gate, 'to_gate')
    if pair not in adjacent_gate_pairs(meeting.gates):
        raise Problem(400, 'not_adjacent_gates')
    return Segment(meeting.meeting_id, entry.entry_id, *pair,
                   receipts.for_gate(entry.entry_id, pair[0]), receipts.for_gate(entry.entry_id, pair[1]))
