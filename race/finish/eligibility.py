from dataclasses import dataclass

from race.course.gates import adjacent_gate_pairs
from race.course.meeting import Meeting, get_open_meeting
from race.gate.entries import RunnerEntry
from race.gate.receipts import CrossingReceipt
from race.splits.results import SplitResult, split


@dataclass(frozen=True)
class FinishEligibility:
    meeting: Meeting
    entry: RunnerEntry
    crossings: tuple[CrossingReceipt, ...]
    splits: tuple[SplitResult, ...]

    @property
    def ready(self):
        return (len(self.crossings) == len(self.meeting.gates)
                and len(self.splits) == len(self.meeting.gates) - 1
                and all(result.status == 'signed' for result in self.splits))


def check_finish_eligibility(catalog, entries, receipts, feed, results, meeting_id, entry_id):
    meeting = get_open_meeting(catalog, meeting_id)
    entry = entries.read_entry(meeting.meeting_id, entry_id)
    crossings = receipts.list_crossings(entry.entry_id)
    if tuple(item.gate_id for item in crossings) != tuple(gate.gate_id for gate in meeting.gates):
        return FinishEligibility(meeting, entry, crossings, ())
    splits = tuple(
        split(catalog, entries, receipts, feed, results, meeting.meeting_id, entry.entry_id, *pair)
        for pair in adjacent_gate_pairs(meeting.gates)
    )
    return FinishEligibility(meeting, entry, crossings, splits)
