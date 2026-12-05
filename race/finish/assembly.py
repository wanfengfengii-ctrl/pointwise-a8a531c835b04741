from dataclasses import dataclass

from race.finish.eligibility import FinishEligibility


@dataclass(frozen=True)
class FinishSegment:
    from_gate: str
    to_gate: str
    seconds: int
    crossing_ids: tuple[int, ...]
    signoff_id: int


@dataclass(frozen=True)
class FinishPayload:
    meeting_id: str
    entry_id: int
    runner_id: str
    gates: tuple[str, ...]
    crossing_ids: tuple[int, ...]
    splits: tuple[FinishSegment, ...]

    @classmethod
    def from_dict(cls, value):
        segments = tuple(
            FinishSegment(part['from_gate'], part['to_gate'], part['seconds'],
                          tuple(part['crossing_ids']), part['signoff_id'])
            for part in value['splits']
        )
        return cls(value['meeting_id'], value['entry_id'], value['runner_id'], tuple(value['gates']),
                   tuple(value['crossing_ids']), segments)


def assemble_finish(eligibility: FinishEligibility):
    if not eligibility.ready:
        raise ValueError('finish assembly requires every official split')
    entry = eligibility.entry
    return FinishPayload(
        eligibility.meeting.meeting_id, entry.entry_id, entry.runner_id,
        tuple(gate.gate_id for gate in eligibility.meeting.gates),
        tuple(receipt.crossing_id for receipt in eligibility.crossings),
        tuple(FinishSegment(result.from_gate, result.to_gate, result.seconds, result.crossing_ids, result.signoff_id)
              for result in eligibility.splits),
    )
